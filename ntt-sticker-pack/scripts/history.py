#!/usr/bin/env python3
"""只读查找同一工作区的系列、台词和小图。历史数据只作参考，不改变审核状态。"""
import argparse
import base64
import html
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from difflib import SequenceMatcher
from pathlib import Path
from PIL import Image, ImageChops, ImageFilter, ImageStat


def clean(line):
    line = unicodedata.normalize("NFKC", line).casefold()
    return ''.join(c for c in line if c.isalnum())


def caption(name):
    return re.sub(r'^\d+(?:-R[1-3]C[1-3])?(?:[-_ .]+|$)', '', Path(name).stem, flags=re.I).strip()


def lines(path):
    result = path.read_text(encoding='utf-8-sig').splitlines()
    if not result or any(not s.strip() for s in result):
        raise ValueError('文案每行一枚，空白格请写「无字」。')
    return ['' if s.strip() == '无字' else s.strip() for s in result]


def projects(root, exclude, stage):
    for p in sorted(root.iterdir()):
        log = p / 'NTT-review.json'
        if p.is_symlink() or p.resolve() == exclude or not log.is_file() or log.is_symlink():
            continue
        try:
            data = json.loads(log.read_text(encoding='utf-8'))
            step = data['steps'][stage]
            rel = step.get('dir') or next((e['folder'] for e in reversed(data['history'])
                                           if e.get('stage') == ('static','gif','promo')[stage]
                                           and e.get('action') == 'submit'), None)
            if not rel:
                continue
            folder = (p / rel).resolve()
            if p.resolve() in folder.parents and folder.is_dir():
                yield str(data['title']), folder
            else:
                print('未读到历史目录', p.name)
        except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError):
            print('历史记录无法解析', p.name)


def media_files(folder):
    for pat in ('*', '*/*'):
        for f in sorted(folder.glob(pat)):
            if any(s.startswith('.') for s in f.relative_to(folder).parts):
                continue
            if f.is_file() and not f.is_symlink() and not f.parent.is_symlink():
                yield f


def prior_lines(root, exclude):
    old = []
    for title, folder in projects(root, exclude, 0):
        txt = folder/'台词.txt'
        if txt.is_file() and not txt.is_symlink():
            phrases = lines(txt)
        else:
            phrases = [caption(f.name) for f in media_files(folder)
                       if re.match(r'^\d+-R[1-3]C[1-3][-_. ].+\.png$', f.name, re.I)]
            if not phrases:
                phrases = [caption(f.name) for f in media_files(folder)
                           if re.match(r'^\d+[-_ .].+\.png$', f.name, re.I) and f.parent != folder]
        old.extend((title, s) for s in phrases if clean(s) and s != '无字')
    return old


def check_lines(phrases, old):
    report = []
    for i, s in enumerate(phrases, 1):
        a = clean(s)
        if not a:
            continue
        for title, prev in old:
            b = clean(prev)
            if a == b or (min(len(a), len(b)) >= 3 and SequenceMatcher(None,a,b).ratio() >= .8):
                report.append(f'{i:02}「{s}」与{title}「{prev}」' + ('相同' if a == b else '相近'))
        old.append((f'本套第{i}枚',s))
    return report


def read_icon(source):
    with Image.open(source) as im:
        if im.format == 'PNG' and im.size == (50, 50):
            return im.convert('RGBA')


def old_icon(folder):
    candidates = list(media_files(folder))
    for f in sorted(candidates, key=lambda f: '聊天' not in f.stem):
        if f.suffix.lower() == '.png' and f.stat().st_size <= 500000:
            im = read_icon(f)
            if im:
                return im
    for f in candidates:
        if f.suffix.lower() == '.zip':
            with zipfile.ZipFile(f) as z:
                for info in z.infolist():
                    if info.filename.lower().endswith('.png') and info.file_size <= 500000 and not info.filename.startswith('__'):
                        im = read_icon(io.BytesIO(z.read(info)))
                        if im:
                            return im


def icons(root, exclude):
    out = []
    for title, folder in projects(root, exclude, 2):
        try:
            im = old_icon(folder)
            if im:
                out.append((title, im))
            else:
                print('未找到历史聊天图', title)
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
            print('历史聊天图损坏或无法读取', title)
    return out


def feature(im):
    # 统一外接框，在预乘 Alpha 下做低通；不让头部的一像素位移主导比较。
    bbox = im.getchannel('A').point(lambda a: 255 if a >= 96 else 0).getbbox()
    if not bbox:
        raise ValueError('聊天图没有可见主体')
    normalized = im.crop(bbox).resize((32,32), Image.Resampling.LANCZOS)
    return normalized.convert('RGBa').filter(ImageFilter.GaussianBlur(1.1))


def distance(a,b):
    def diff(y):
        r,g,blue,alpha = ImageStat.Stat(ImageChops.difference(a, y)).mean
        return (r+g+blue)/3*.72 + alpha*.28
    return round(min(diff(b), diff(b.transpose(Image.Transpose.FLIP_LEFT_RIGHT))), 2)


def rank(im, archive):
    probe = feature(im)
    return sorted([(distance(probe,feature(pic)),title,pic) for title,pic in archive], key=lambda x:x[0])


def conflict(im, archive):
    hits = rank(im,archive)
    if hits and hits[0][0] < LIMIT:
        return f'聊天图和「{hits[0][1]}」过近（差异值 {hits[0][0]}），请更换主题轮廓、大色块或动作。'
    return ''


LIMIT = 16.0


def icon_url(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def comparison(title, current, archive):
    items = ([(0, title, current)] + rank(current, archive)) if current else [(None,t,im) for t,im in archive]
    if current:
        # 确定性乱序便于送审时核对页面，不把本期固定在左上角。
        items.sort(key=lambda t:hashlib.sha256(t[2].tobytes()+t[1].encode()).digest())
    notes = ''
    row = ''
    for i,(score,name,im) in enumerate(items):
        tag = '本期' if im is current else ('' if score is None else ('过近 · ' if score < LIMIT else '')+str(score))
        url = icon_url(im)
        row += f'<img width="50" height="50" alt="第{i+1}项" src="{url}">'
        notes += f'<div><img width="50" height="50" alt="" src="{url}"><b>{i+1} · {html.escape(name)}</b><small>{tag}</small></div>'
    explain = ('本期与旧图已混排。先找出本期，再展开名称核对。差异值越小越接近。' if current else '这里显示同一工作区中可读取的历史系列。')
    if not archive:
        explain += ' 未找到历史图，尚未做跨系列比较。'
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>糯团团 · 聊天栏对照</title><style>
body{{max-width:1060px;margin:5vh auto;padding:0 4%;font:16px/1.6 system-ui;color:#372b27;background:#f7f5f0}}
section,div{{background:white;border-radius:14px;padding:16px;display:flex;flex-wrap:wrap;gap:16px}}
.dark{{background:#26252b;margin:10px 0}}.mini img{{width:32px;height:32px}}
article{{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px}}div{{flex-direction:column;align-items:center;gap:4px;font-size:14px}}
small{{color:#985036}}h2{{margin-top:2em;font-size:18px}}</style>
<h1>糯团团 · 聊天栏对照</h1><p>{explain}</p>
<h2>50 px · 浅底和深底</h2><section>{row}</section><section class="dark">{row}</section>
<h2>32 px · 缩小后</h2><section class="mini">{row}</section><details style="margin-top:24px"><summary style="cursor:pointer">展开名称与差异值</summary><article>{notes}</article></details></html>'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    sub = p.add_subparsers(dest='mode', required=True)
    text = sub.add_parser('text')
    text.add_argument('file',type=Path)
    chat = sub.add_parser('icons')
    chat.add_argument('output', type=Path)
    chat.add_argument('--candidate', type=Path)
    a = p.parse_args()
    project = a.project.resolve()
    if a.mode == 'text':
        old = prior_lines(project.parent, project)
        print('参照历史台词',len(old),'条')
        print('\n'.join(check_lines(lines(a.file),old)) or '未发现重复')
    else:
        archive = icons(project.parent,project)
        im = read_icon(a.candidate) if a.candidate else None
        if a.candidate and not im:
            p.error('候选须为 50×50 PNG')
        with a.output.open('x', encoding='utf-8') as f:
            f.write(comparison(project.name,im,archive))
        print('历史聊天图',len(archive),'张')
        if im and conflict(im,archive):
            p.error(conflict(im,archive))


if __name__ == '__main__':
    main()
