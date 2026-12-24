#!/usr/bin/env python3
"""只在已审静态对应的 GIF 草稿中分组试样、渲染和记录助手的实际目检。"""
import argparse
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageDraw, __version__ as pillow
from check_media import inspect_cached
from motion_engine import prepare
from motion_review import sheets
from review import STATE, current, require, save, verify

LOG = '动图进度.json'
PHASES = ('绘制', '预检', '渲染', '目检', '返修', '打包', '暂停')
SCRIPTS = Path(__file__).resolve().parent


def folder(root, data):
    return root / '工作' / ('动效批次-v%d' % data['steps'][1]['version'])


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    require(path.is_file() and not path.is_symlink(), f'文件缺失或不是普通文件 {path}')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_directory(work):
    require(not work.parent.is_symlink() and not work.is_symlink(), '工作目录不能是符号链接')
    if work.exists():
        require(not any(p.is_symlink() for p in work.rglob('*')), '批次目录不能包含符号链接')


class Sequence:
    """复杂逐帧原画和自定义渲染器共用批处理入口，不加载项目中的可执行代码。"""
    def __init__(self, path):
        frames = sorted(p for p in path.iterdir() if p.suffix.lower() == '.png')
        self.count = len(frames)
        require(36 <= self.count <= 44 and frames == [path/f'{i:04}.png' for i in range(self.count)],
                '请提供连续的 0000.png 起始帧，共 36–44 帧')
        for frame in frames:
            with Image.open(frame) as im:
                require(im.format == 'PNG' and im.size == (240, 240) and im.n_frames == 1
                        and ('A' in im.getbands() or 'transparency' in im.info),
                        f'{frame.name} 须为带透明通道的单帧 240×240 PNG')
        self.files = frames[:]
        keys = path/'keys.json'
        require(keys.is_file(), '请用 keys.json 列出原画对应的代表帧号')
        self.keys = read(keys)
        require(isinstance(self.keys, list) and len(self.keys) >= 5
                and all(type(i) is int and 0 <= i < self.count for i in self.keys)
                and self.keys[0] == 0 and self.keys == sorted(set(self.keys)), '代表帧须从 0 开始，递增且不少于 5 帧')
        self.files.append(keys)

    def render(self, i):
        with Image.open(self.files[i]) as im:
            require(im.format == 'PNG' and im.size == (240, 240) and im.n_frames == 1,
                    f'原画帧 {i:04} 须为 240×240 单帧 PNG')
            return im.convert('RGBA')


def inputs(work, k, still):
    plan = work/'方案'/f'{k:02}'/'plan.json'
    seq = work/'连续帧'/f'{k:02}'
    require(plan.is_file() != seq.is_dir(), f'{k:02} 请提供一份 plan.json 或连续帧，两者只能选一种')
    obj = prepare(plan) if plan.is_file() else Sequence(seq)
    spec = [pillow, 20, sha(still), still.name]
    for name in ('motion_batch.py', 'motion_engine.py', 'prepare.py', 'encode_gif.py',
                 'check_media.py', 'motion_review.py'):
        spec.append(sha(SCRIPTS/name))
    spec.extend((str(p.relative_to(work)), sha(p)) for p in obj.files)
    return obj, hashlib.sha256(json.dumps(spec).encode()).hexdigest()


def preview(obj, still, out):
    count = len(obj.keys) + 1
    cols = min(6, count)
    sheet = Image.new('RGB', (240*cols, 262*((count+cols-1)//cols)), '#fff4df')
    draw = ImageDraw.Draw(sheet)
    poses = set()
    for j, i in enumerate([None, *obj.keys]):
        if i is None:
            with Image.open(still) as src:
                im = src.convert('RGBA')
        else:
            im = obj.render(i)
            poses.add(hashlib.sha256(im.convert('RGBa').tobytes()).digest())
        x, y = 240*(j % cols), 262*(j // cols)
        draw.rectangle((x, y, x+239, y+21), fill='#60483f')
        draw.text((x+6, y+4), 'PNG' if i is None else f'{i:04}', fill='white')
        sheet.paste(im, (x, y+22), im)
    require(len(poses) >= 3, '代表帧不足三种可见姿势，请补画或重新选择接触和峰值帧')
    sheet.save(out, compress_level=2)


def gif_path(base, still):
    return base/'成品'/still.with_suffix('.gif').name


def check_item(work, k, still, row, staged=None, seen=False):
    require(row.get('gif'), f'{k:02} 尚未完成渲染')
    require(inputs(work, k, still)[1] == row['source'], f'{k:02} 源文件已改，请重新预检、渲染及目检')
    require(sha(gif_path(work, still)) == row['gif'], f'{k:02} GIF 与渲染记录不符')
    require(snapshot(work/'逐帧'/f'{k:02}') == row['sheets'], f'{k:02} 逐帧检查图缺失或变化')
    if seen:
        require(row.get('seen'), f'{k:02} 缺少实际逐帧目检记录')
    for base in (work, staged) if staged else (work,):
        if base == staged:
            require(sha(gif_path(base, still)) == row['gif'], f'{k:02} 已打包 GIF 与目检版本不符')
        require(snapshot(base/'资料'/'批次关键帧'/f'{k:02}') == row['keys'], f'{k:02} 关键帧不符')


def snapshot(path):
    return {p.name: sha(p) for p in sorted(path.iterdir())
            if p.name not in ('.DS_Store', 'Thumbs.db', 'desktop.ini')} if path.is_dir() else {}


def publish(work, k, row, base, new, out):
    # Validate every destination before changing any. Keep prior managed artifacts
    # outside the upload tree and restore them if a later rename fails.
    previous = row.get('previous') or {}
    moves = [(base/'keys', work/'资料'/'批次关键帧'/f'{k:02}', 'keys'),
             (base/'sheets', work/'逐帧'/f'{k:02}', 'sheets')]
    old = []
    for _, dest, label in moves:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            require(previous.get(label) == snapshot(dest), f'已有变更的资料，请先留档 {dest}')
            old.append((dest, label))
    for path in (work/'成品').glob('*.gif'):
        if path.name == previous.get('name') or path == out:
            require(previous.get('name') == path.name and previous.get('gif') == sha(path),
                    f'成品被改动，请先留档 {path}')
            old.append((path, path.name))
    require(not out.exists() or any(path == out for path, _ in old), '已存在同名输出')
    restored, installed = [], []
    try:
        if old:
            archive = work/'旧稿'
            archive.mkdir(exist_ok=True)
            backup = Path(tempfile.mkdtemp(dir=archive, prefix=f'{k:02}-'))
            for path, label in old:
                path.rename(backup/label)
                restored.append((backup/label, path))
        for src, dest, _ in [*moves, (new, out, 'gif')]:
            src.rename(dest)
            installed.append((dest, src))
    except OSError:
        for src, dest in reversed(installed):
            src.rename(dest)
        for src, dest in reversed(restored):
            src.rename(dest)
        raise


def process(work, k, still, row, mode):
    start = time.perf_counter()
    obj, fingerprint = inputs(work, k, still)
    out = gif_path(work, still)
    proof = work/'预检'/f'{k:02}.png'
    original = row.get('gif')
    if mode == 'proof':
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            path = Path(tmp)/'sheet.png'
            preview(obj, still, path)
            if proof.exists():
                require(row.get('proof') == sha(proof), f'预检图被修改，请先留档 {proof}')
            path.replace(proof)
        if fingerprint != row.get('source') or (original and
                (not out.is_file() or not (work/'逐帧'/f'{k:02}').exists()
                 or not (work/'资料'/'批次关键帧'/f'{k:02}').exists())):
            previous = ({field: row[field] for field in ('name', 'gif', 'keys', 'sheets')}
                        if original else row.get('previous'))
            row = {'previous': previous}
        row.update(source=fingerprint, proof=sha(proof), count=obj.count)
        return row, {'预检': time.perf_counter()-start}, '已生成预检图'
    require(row.get('source') == fingerprint and row.get('proof') == sha(proof),
            '预检缺失或源文件发生变化，请重新 proof 并看图')
    if original:
        check_item(work, k, still, row)
        return row, {}, '内容未变，复用成品'
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        base = Path(tmp)
        frames = base/'frames'
        keys = base/'keys'
        keys.mkdir()
        if isinstance(obj, Sequence):
            frames = obj.files[0].parent
        else:
            frames.mkdir()
            for i in range(obj.count):
                obj.render(i).save(frames/f'{i:04}.png', compress_level=2)
        for i in obj.keys:
            shutil.copyfile(frames/f'{i:04}.png', keys/f'{i:04}.png')
        t1 = time.perf_counter()
        new = base/out.name
        completed = subprocess.run([sys.executable, '-B', SCRIPTS/'encode_gif.py', frames, new,
                                    '--fps', '20'], capture_output=True, text=True)
        require(completed.returncode == 0, completed.stderr[-800:])
        t2 = time.perf_counter()
        motion = {}
        _, _, warnings, _ = inspect_cached(new, 'gif', work.parent.parent, motion=motion)
        require(motion[k][1]['ms'] == [50]*obj.count, '成品帧数或帧间隔与方案不符')
        sheets({k: new}, base/'sheets')
        require(inputs(work, k, still)[1] == fingerprint, '制作中源文件有变，请重新预检')
        row.update(gif=sha(new), name=out.name, keys=snapshot(keys),
                   sheets=snapshot(base/'sheets'), warnings=warnings)
        publish(work, k, row, base, new, out)
        row.pop('previous', None)
        return row, {'渲染': t1-start, '编码': t2-t1, '自动检查': time.perf_counter()-t2}, '已导出，待逐帧目检'

def scope(data):
    return data['steps'][1].get('only') or list(range(1, data['count']+1))


def check_submission(root, data, staged):
    work = folder(root, data)
    if not work.exists() and not (staged/'资料'/'批次关键帧').exists():
        return  # Existing manual workflow or a legacy project.
    safe_directory(work)
    require((work/LOG).is_file(), '动图进度记录缺失，请恢复并核对工作稿')
    require(not (work/'.batch-lock').exists(), '批次仍在运行，稍后再提交')
    state = read(work/LOG)
    from deliver import source_files
    stills = source_files(root, data, 0)
    for k in scope(data):
        check_item(work, k, stills[k], state['items'].get(str(k), {}), staged, seen=True)


def phase(state, name):
    now = time.time()
    old = state.get('phase')
    if old:
        totals = state['elapsed']
        totals[old] = totals.get(old, 0) + max(0, now - state['since'])
    state.update(phase=name, since=now)


def summary(state, ids):
    rows = state['items']
    phase(state, state['phase'])
    print(f"本批 {len(ids)} 枚 · {state['phase']} · 试样 {state['pilot']:02}")
    for label, field in [('已预检出图', 'proof'), ('已渲染', 'gif'), ('已目检', 'seen')]:
        done = [str(k) for k in ids if rows.get(str(k), {}).get(field)]
        print(f'{label} {len(done)}/{len(ids)}', ' '.join(done))
    for label, counters in [('阶段经过时间（含等待）', state['elapsed']), ('各任务累计（并行可重叠）', state['jobs'])]:
        print(label, ' '.join(f'{name} {seconds:.2f}s' for name, seconds in counters.items()))


def run(args):
    root = args.project.resolve()
    data = read(root/STATE)
    require(current(data) == 1 and data['steps'][1]['state'] == 'draft', '须先通过整套静态，且处于动图草稿阶段')
    verify(root, data)
    work = folder(root, data)
    safe_directory(work)
    require(args.cmd in ('status', 'start') or (work/LOG).is_file(), '先 start --pilot <最难编号>')
    if args.cmd == 'start':
        require(args.pilot in scope(data), '试样请选择本批最难的编号')
    if args.cmd == 'status':
        return operate(root, data, work, args)
    work.mkdir(parents=True, exist_ok=True)
    lock = work/'.batch-lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('此批次正在运行，勿同时执行两条命令。并行处理请使用 --jobs。')
    try:
        require(read(root/STATE) == data, '项目阶段有变，请重新核对')
        return operate(root, data, work, args)
    finally:
        lock.rmdir()


def operate(root, data, work, args):
    log = work/LOG
    ids = scope(data)
    if args.cmd == 'start':
        require(args.pilot in ids, '试样请选择本批最难的编号')
        require(not log.exists(), '本批已有记录，请执行 status 续作')
        for name in ('资料', '成品', '预检', '逐帧', '方案', '连续帧'):
            (work/name).mkdir(exist_ok=True, parents=True)
        state = dict(items={}, jobs={}, elapsed={}, events=[], pilot=args.pilot)
        phase(state, '绘制')
        save(log, state)
        print('工作稿', work)
        return
    require(log.exists(), '先 start --pilot <最难编号>')
    state = read(log)
    from deliver import source_files
    stills = source_files(root, data, 0)
    if args.cmd in ('status', 'mark'):
        if args.cmd == 'mark':
            phase(state, args.phase)
            save(log, state)
        # Report only live results. Keep original snapshots on disk for recovery.
        for k in ids:
            row = state['items'].get(str(k), {})
            if not row:
                continue
            try:
                if row.get('gif'):
                    check_item(work, k, stills[k], row)
                else:
                    require(inputs(work, k, stills[k])[1] == row['source'], '源文件已变化')
                    require(sha(work/'预检'/f'{k:02}.png') == row['proof'], '预检图已变化')
            except (ValueError, OSError, KeyError, TypeError) as exc:
                print(f'{k:02} 待重新核对，{exc}')
                state['items'].pop(str(k))
        summary(state, ids)
        return
    selected = args.only or ids
    require(len(set(selected)) == len(selected) and set(selected) <= set(ids), '编号重复、超出范围或已锁定')
    rows, pilot = state['items'], state['pilot']
    if args.cmd == 'seen':
        require(args.note.strip(), '写明实际检查范围与结果，不能用程序自动代填')
        for k in selected:
            check_item(work, k, stills[k], rows.get(str(k), {}))
        for k in selected:
            rows[str(k)]['seen'] = args.note.strip()
        state['events'].append(dict(at=time.time(), action='seen', ids=selected, note=args.note.strip()))
        phase(state, '打包' if all(rows.get(str(n), {}).get('seen') for n in ids) else '绘制')
        save(log, state)
        summary(state, ids)
        return

    if selected != [pilot]:
        check_item(work, pilot, stills[pilot], rows.get(str(pilot), {}), seen=True)
    phase(state, '预检' if args.cmd == 'proof' else '渲染')
    save(log, state)
    failed = []
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=min(args.jobs, len(selected))) as pool:
        futures = {pool.submit(process, work, k, stills[k], rows.get(str(k), {}), args.cmd): k
                   for k in selected}
        for index, future in enumerate(as_completed(futures), 1):
            k = futures[future]
            try:
                row, seconds, msg = future.result()
            except Exception as exc:
                failed.append(k)
                print(f'{k:02} 失败，{exc}', file=sys.stderr, flush=True)
                continue
            rows[str(k)] = row
            for name, elapsed in seconds.items():
                state['jobs'][name] = state['jobs'].get(name, 0) + elapsed
            state['events'].append(dict(at=time.time(), action=args.cmd, id=k, seconds=seconds, result=msg))
            save(log, state)
            print(f'{index}/{len(selected)}  {k:02} {msg}', *row.get('warnings', []), flush=True)
    phase(state, '返修' if failed else '目检')
    save(log, state)
    print(f'本轮经过 {time.perf_counter()-started:.2f}s', work/('预检' if args.cmd == 'proof' else '逐帧'))
    require(not failed, f'请修正后只重跑失败编号 {sorted(failed)}')


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    cmds = p.add_subparsers(dest='cmd', required=True)
    cmds.add_parser('start').add_argument('--pilot', required=True, type=int)
    cmds.add_parser('status')
    cmds.add_parser('mark').add_argument('phase', choices=PHASES)
    for name in ('proof', 'render', 'seen'):
        cmd = cmds.add_parser(name)
        cmd.add_argument('--only', nargs='+', type=int, required=name == 'seen')
        if name == 'seen':
            cmd.add_argument('--note', required=True)
        else:
            cmd.add_argument('--jobs', type=int, choices=range(1, 5),
                             default=min(3, max(1, (os.cpu_count() or 2)//2)))
    return p


if __name__ == '__main__':
    try:
        run(parser().parse_args())
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        sys.exit(f'动图批次未完成。{error}')

