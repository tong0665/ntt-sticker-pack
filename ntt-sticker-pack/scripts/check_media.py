#!/usr/bin/env python3
"""只读检查单枚表情或五张上传配图。需 Python 3.9+ 和 Pillow 10+。"""
import argparse
import base64
import hashlib
import hmac
from io import BytesIO
import json
import os
import re
import stat
import sys
import tempfile
import zlib
from pathlib import Path

try:
    import PIL
    from PIL import Image, ImageSequence, ImageChops, ImageStat
    from prepare import border_pixels
    from statistics import median
except ImportError:
    raise SystemExit('请先在当前 Python 环境安装 Pillow 10 或更高版本。')


PROMO = {(750, 400): '横幅', (750, 560): '赞赏引导', (750, 750): '赞赏致谢',
         (240, 240): '封面', (50, 50): '聊天图'}


def number(stem):
    grid = re.match(r'^(\d+)-R([1-3])C([1-3])(?!\d)', stem, re.I)
    if grid:
        page, row, col = map(int, grid.groups())
        return (page - 1) * 9 + (row - 1) * 3 + col
    flat = re.match(r'^(\d+)(?:$|[-_ .])', stem)
    if flat and not re.match(r'^\d+-R\d+C', stem, re.I):
        return int(flat[1])
    raise ValueError('缺少有效编号，文件名可用 01-R1C1 或 01-文案')


def motion_flags(thumbs):
    """Visible differences on premultiplied 48px thumbnails, including the seam."""
    def distance(a, b):
        return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 4

    n = len(thumbs)
    diffs = [distance(thumbs[i], thumbs[(i + 1) % n]) for i in range(n)]
    # An isolated pop on a still pose has only two active transitions.
    # Do not use the pop itself as the baseline in that case.
    active = [v for v in diffs if v > .1]
    typical = median(active if len(active) > 2 else diffs)
    flagged, notes = set(), []
    if diffs[-1] > max(4, typical * 3):
        flagged.update((n - 1, 0))
        notes.append(f'首尾跳变偏大（帧号 {n-1:02} → 00）')
    jumps = [i for i in range(n - 1) if diffs[i] > max(5, typical * 4)]
    if jumps:
        for i in jumps:
            flagged.update((i, i + 1))
        notes.append('相邻帧跳变偏大（帧号 ' + '、'.join(f'{i:02} → {i+1:02}' for i in jumps) + '）')
    # Look for A-B-A pops, even when the odd frame is first or last.
    flashes = []
    for i in range(n):
        short = min(diffs[i - 1], diffs[i])
        if (short > max(1, typical * 1.4)
                and distance(thumbs[i - 1], thumbs[(i + 1) % n]) < short * .55):
            flashes.append(i)
    if flashes:
        flagged.update(flashes)
        notes.append('疑似单帧闪回（帧号 ' + '、'.join(f'{i:02}' for i in flashes) + '）')
    return diffs, sorted(flagged), notes


def frame_url(rgba):
    out = BytesIO()
    rgba.save(out, format='PNG', compress_level=2)
    return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode('ascii')


def inspect(path, mode, *, snapshot=None, motion=None):
    size = path.stat().st_size if snapshot is None else len(snapshot)
    warnings = []
    with Image.open(path if snapshot is None else BytesIO(snapshot)) as im:
        fmt, dims = im.format, im.size
        info = f'{fmt} {dims[0]}×{dims[1]}  {size} B'
        if mode == 'promo':
            if dims not in PROMO:
                raise ValueError(f'{info}，配图尺寸不符')
            if size > 500_000:
                raise ValueError(f'{info}，超过 500000 字节')
            key = PROMO[dims]
            formats = ('PNG', 'JPEG') if dims == (750, 400) else ('PNG',)
        else:
            key = number(path.stem)
            formats = ('GIF',) if mode == 'gif' else ('PNG',)
            if dims != (240, 240):
                raise ValueError(f'{info}，应为 240×240')
        if fmt not in formats or Image.registered_extensions().get(path.suffix.lower()) != fmt:
            raise ValueError(f'{info}，应为 {"/".join(formats)} 且扩展名须匹配')
        if mode == 'gif' and im.info.get('loop') != 0:
            raise ValueError('未设置无限循环')
        if mode != 'gif' and im.n_frames != 1:
            raise ValueError('应为单帧静态图')

        frames, times, thumbs = [], [], []
        borders = []
        touches = False
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            frame.load()
            if mode == 'promo':
                rgba = frame.convert('RGBA')
                if not rgba.getbbox():
                    raise ValueError('画面全透明')
                if dims == (50,50):
                    a = rgba.getchannel('A')
                    area = a.point(lambda x:255 if x>=128 else 0)
                    if a.getextrema()[0] != 0 or area.histogram()[255] < 250:
                        raise ValueError('聊天图须有真实透明底和清楚的大主体')
                    x,y,r,b = area.getbbox()
                    if min(x,y,50-r,50-b)<1:
                        raise ValueError('聊天图主体触边')
                return key, info, warnings, None
            rgba = frame.convert('RGBA')
            alpha = rgba.getchannel('A')
            low, high = alpha.getextrema()
            if low or not high:
                raise ValueError(f'帧号 {i:02} 缺少透明背景或全透明')
            # 排除缩放时透明像素产生的极低 Alpha 噪声。
            a = alpha.tobytes()
            touches |= max(a[:240] + a[-240:] + a[::240] + a[239::240]) >= 16
            # 预乘 Alpha 后再比较，忽略完全透明区域里的隐藏 RGB。
            premultiplied = rgba.convert('RGBa')
            frames.append(hashlib.sha256(premultiplied.tobytes()).digest())
            if mode=='gif':
                thumbs.append(premultiplied.resize((48,48)))
                if motion is not None:
                    motion.setdefault('frames', []).append(frame_url(rgba))
            if i == 0 or (i + 1) % 5 == 0:
                borders.append(border_pixels(rgba))
            times.append(frame.info.get('duration', 0))
        if any(v[0]<.82 or v[1]<.68 or v[2]<.21 or v[3]>.65 for v in borders):
            warnings.append('抽检白边覆盖偏离约 3 px，请看深色底')
        if touches:
            warnings.append('外缘触边，请检查裁切')
        if mode == 'gif':
            if len(set(frames)) < 2:
                raise ValueError('需要至少两帧不同的可见画面')
            if len(set(frames)) < 3:
                raise ValueError('只有两个不同画面，缺少真实中间动作')
            if min(times) <= 0:
                raise ValueError('存在无时长帧')
            diffs, flags, notices = motion_flags(thumbs)
            if motion is not None:
                motion.update(ms=times, flags=flags)
            warnings.extend(notices)
            if len(set(frames)) < len(frames)*.45 or max(diffs)<.45:
                warnings.append('重复帧较多或可见动作过小')
            if frames[0]==frames[-1]:
                warnings.append('首尾帧重复，复核循环停顿')
            info += f'  {len(frames)} 帧  {sum(times)/1000:.2f} s  无限循环'
            if min(times) < 30 or max(times) > 150 or not 1800 <= sum(times) <= 2200 or not 17 <= len(times)*1000/sum(times) <= 23:
                warnings.append('请复核帧间隔、总时长与流畅度')
        return key, info, warnings, hashlib.sha256(b''.join(frames)).digest()


def _local_key(root):
    """Keep the authentication key outside any portable project cache."""
    base = Path(os.environ.get('XDG_CACHE_HOME', ''))
    if not base.is_absolute():
        if sys.platform == 'darwin':
            base = Path.home() / 'Library' / 'Caches'
        elif os.name == 'nt':
            base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
        else:
            base = Path.home() / '.cache'
    folder = base / 'ntt-sticker-pack'
    if folder.is_symlink() or folder.resolve().is_relative_to(root):
        raise OSError('无法在项目外安全保存缓存密钥')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / 'motion-v1.key'
    if not path.exists():
        # The first concurrent creator wins. A reader seeing a partial key skips this hit.
        try:
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as f:
                f.write(os.urandom(32))
        except FileExistsError:
            pass
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size != 32
            or (os.name == 'posix' and (info.st_mode & 0o077 or info.st_uid != os.getuid()))):
        raise OSError('本机缓存密钥不可用')
    key = path.read_bytes()
    if len(key) != 32:
        raise OSError('本机缓存密钥不完整')
    return key


def _cache_entry(root, content):
    folder = root.resolve()
    key = _local_key(folder)
    for part in ('工作', '.ntt-cache', 'motion-v1'):
        folder /= part
        if folder.is_symlink():
            raise OSError('缓存路径不能是符号链接')
        folder.mkdir(mode=0o700, exist_ok=True)
    # File contents, never paths or mtimes. All check thresholds and PNG parameters
    # are part of the source fingerprint. Page metadata and stills stay uncached.
    versions = ('gif-v1', PIL.__version__, sys.version_info[:3], zlib.ZLIB_RUNTIME_VERSION,
                getattr(Image.core, 'zlib_version', ''))
    tag = hashlib.sha256(json.dumps(versions).encode())
    for name in ('check_media.py', 'prepare.py', 'quality.py', 'motion_review.py'):
        tag.update(hashlib.sha256(Path(__file__).with_name(name).read_bytes()).digest())
    tag.update(content)
    return folder / (tag.hexdigest() + '.cache'), hmac.new(key, tag.digest(), 'sha256')


_MAX_ENTRY = 32 * 1024 * 1024


def _write_entry(path, auth, payload):
    raw = json.dumps(payload, separators=(',', ':')).encode()
    if len(raw) + 32 > _MAX_ENTRY:
        return
    auth.update(raw)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(auth.digest())
            out.write(raw)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def inspect_cached(path, mode, root, *, motion=None):
    """Same result as inspect. Cache only successful per-GIF checks, never a set or approval."""
    if mode != 'gif' or root is None:
        return inspect(path, mode)
    if path.is_symlink() or not path.is_file():
        raise ValueError('动图须为普通文件')
    k = number(path.stem)
    if Image.registered_extensions().get(path.suffix.lower()) != 'GIF':
        raise ValueError('应为 GIF 且扩展名须匹配')
    raw = path.read_bytes()
    content = hashlib.sha256(raw).digest()
    entry = hit = None
    try:
        entry, auth = _cache_entry(root, content)
        info = entry.lstat()
        if stat.S_ISREG(info.st_mode) and 32 < info.st_size <= _MAX_ENTRY:
            with entry.open('rb') as f:
                record = f.read(info.st_size + 1)
            body = record[32:]
            check = auth.copy()
            check.update(body)
            if hmac.compare_digest(check.digest(), record[:32]):
                desc, warnings, digest, item = json.loads(body)
                hit = (k, desc, warnings, bytes.fromhex(digest))
    except (OSError, ValueError, TypeError, RuntimeError):
        pass  # Missing, malformed or read-only cache: inspect the original GIF.
    if hit is None:
        if entry is None and motion is None:
            return inspect(path, mode, snapshot=raw)
        item = {}
        hit = inspect(path, mode, snapshot=raw, motion=item)
        if entry is not None and not entry.is_symlink():
            try:
                _write_entry(entry, auth, [hit[1], hit[2], hit[3].hex(), item])
            except OSError:
                pass
    if motion is not None:
        motion[k] = (content, item)
    return hit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('static', 'gif', 'promo'))
    parser.add_argument('directory', type=Path, help='仅检查本层非隐藏文件')
    parser.add_argument('--count', type=int, default=18, help='单枚表情数量，配图固定为 5')
    args = parser.parse_args()
    if not args.directory.is_dir() or args.count < 1:
        parser.error('请选择现有目录，数量须为正整数')
    expected = set(PROMO.values()) if args.mode == 'promo' else set(range(1, args.count + 1))
    missing, seen, failed = expected.copy(), {}, False
    paths = sorted(p for p in args.directory.iterdir() if not p.name.startswith('.') and p.is_file())
    for path in paths:
        try:
            key, info, warnings, digest = inspect(path, args.mode)
            if key not in expected:
                raise ValueError(f'编号 {key} 超出范围')
            if key not in missing:
                raise ValueError(f'重复编号或配图规格 {key}')
            if digest is not None:
                if digest in seen:
                    raise ValueError(f'画面与 {seen[digest]} 完全相同')
                seen[digest] = path.name
            missing.remove(key)
            print('通过', path.name, info, *(f'提醒：{w}' for w in warnings))
        except Exception as error:
            print('失败', path.name, str(error))
            failed = True
    if missing:
        print('缺少', *sorted(missing))
    print(f'已核对 {len(paths)} 个文件，符合规格 {len(expected) - len(missing)}/{len(expected)}。')
    return int(failed or bool(missing))


if __name__ == '__main__':
    raise SystemExit(main())
