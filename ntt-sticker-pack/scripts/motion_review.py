#!/usr/bin/env python3
"""用最终 GIF 生成离线逐帧页或编号检查图。所有帧号从 0 开始。"""
import argparse
import base64
import hashlib
import json
from pathlib import Path

from check_media import frame_url, motion_flags, number
from PIL import Image, ImageDraw, ImageSequence
from history import caption

PAGE = '逐帧对照.html'
TEMPLATE = Path(__file__).resolve().parents[1] / 'assets' / 'motion-review.html'


def decoded(path):
    """Pillow applies the GIF's disposal mode before each next frame."""
    with Image.open(path) as gif:
        if gif.format != 'GIF' or gif.size != (240, 240):
            raise ValueError(f'{path.name} 需为 240×240 GIF')
        for frame in ImageSequence.Iterator(gif):
            ms = frame.info.get('duration', 0)
            if ms <= 0:
                raise ValueError(f'{path.name} 含零时长帧')
            yield frame.convert('RGBA'), ms


def png_url(raw):
    return 'data:image/png;base64,' + base64.b64encode(raw).decode('ascii')


def make_page(data, files, stills, *, motion=None):
    """Match approved static artwork by number, never by a filename's sort order."""
    if files.keys() != stills.keys():
        raise ValueError('逐帧对照需要按编号一一匹配的静态稿与动图')
    row = data['steps'][1]
    items = []
    for k, path in sorted(files.items()):
        if motion is not None and k in motion:
            content, item = motion[k]
            if hashlib.sha256(path.read_bytes()).digest() != content:
                raise ValueError(f'{path.name} 在检查后发生了变化，请重新打包')
            frames, times, flags = item['frames'], item['ms'], item['flags']
        else:
            frames, times, thumbs = [], [], []
            for rgba, ms in decoded(path):
                frames.append(frame_url(rgba))
                times.append(ms)
                thumbs.append(rgba.convert('RGBa').resize((48, 48)))
            _, flags, _ = motion_flags(thumbs)
        items.append(dict(id=k, name=caption(path.name) or '无字',
                          still=png_url(stills[k].read_bytes()), frames=frames, ms=times, flags=flags))
    payload = dict(title=data['title'], version=row['version'], only=row.get('only') or [], items=items)
    # Titles and filenames are project data, including in a local HTML file.
    packed = json.dumps(payload, separators=(',', ':')).replace('<', r'\u003c')
    return TEMPLATE.read_text(encoding='utf-8').replace('__NTT_DATA__', packed)


def sheets(files, output):
    """Write native-size pages outside the upload folder. Never draw on the frames."""
    output.mkdir(parents=True, exist_ok=False)
    for k, path in sorted(files.items()):
        count = 0
        for i, (rgba, ms) in enumerate(decoded(path)):
            cell = i % 20
            if not cell:
                page = Image.new('RGB', (5 * 240, 4 * 262), '#ede8df')
                draw = ImageDraw.Draw(page)
            x, y = cell % 5 * 240, cell // 5 * 262
            dark = bool(i // 20 % 2)
            draw.rectangle((x, y, x + 239, y + 21), fill='#60483f')
            draw.text((x + 7, y + 4), f'{k:02}   /   {i:04}    {ms} ms', fill='white')
            draw.rectangle((x, y + 22, x + 239, y + 261), fill='#272631' if dark else '#fff4df')
            page.paste(rgba, (x, y + 22), rgba)
            count += 1
            if cell == 19:
                page.save(output / f'{k:02}-{i-19:04}-{i:04}.png')
        if count % 20:
            rows = (count % 20 + 4) // 5
            page.crop((0, 0, page.width, rows * 262)).save(
                output / f'{k:02}-{count-count%20:04}-{count-1:04}.png')
        print(f'{k:02}  {path.name}  {count} 帧')


def main():
    parser = argparse.ArgumentParser(description='从 GIF 解码完整画面，输出每页最多 20 帧的检查图。')
    parser.add_argument('directory', type=Path, help='单枚 GIF 目录')
    parser.add_argument('output', type=Path, help='工作区里的新目录')
    parser.add_argument('--only', type=int, nargs='+', help='只查看指定的整套序号')
    args = parser.parse_args()
    src, dst = args.directory.resolve(), args.output.resolve()
    if src == dst or src in dst.parents:
        parser.error('检查图请放在成品目录之外')
    files = {}
    try:
        for f in src.iterdir():
            if f.name.startswith('.') or f.suffix.lower() != '.gif':
                continue
            k = number(f.stem)
            if args.only and k not in args.only:
                continue
            if k in files or k < 1:
                raise ValueError(f'编号无效或重复 {k}')
            files[k] = f
        missing = set(args.only or []) - files.keys()
        if missing or not files:
            raise ValueError(f'未找到所需 GIF {sorted(missing)}')
        sheets(files, dst)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
