#!/usr/bin/env python3
"""第三步的上架文案。按已审 GIF 文件名生成填写模板，复核并排版，保留原句。"""
import argparse
import hashlib
import html
import json
import unicodedata
from pathlib import Path

INPUT = '上架文案.json'
OUTPUT = '上架文案.txt'
NAMES, INTRO, TIPS, KEYS = '专辑名称', '简介', '赞赏引导语', '快捷触发用语'


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        key = unicodedata.normalize('NFC', key)
        if key in obj:
            raise ValueError(f'上架文案中重复填写了「{key}」')
        obj[key] = value
    return obj


def template(gifs):
    return {NAMES: ['']*5, INTRO: '', TIPS: ['']*5,
            KEYS: {unicodedata.normalize('NFC', gifs[k].name): '' for k in sorted(gifs)}}


def check_text(value, limit, label):
    if not isinstance(value, str) or value != value.strip() or not value or not value.isprintable():
        raise ValueError(f'{label} 须为一行非空文字，去掉首尾空格和不可见字符')
    if len(value) > limit:
        raise ValueError(f'{label} 有 {len(value)} 字，最多 {limit} 字，请改写')
    if not any(c.isalnum() for c in value):
        raise ValueError(f'{label} 不能只有符号')


def validate(doc, gifs):
    expected = template(gifs)
    if not isinstance(doc, dict) or doc.keys() != expected.keys():
        raise ValueError('请按上架文案模板完整填写专辑名称、简介、赞赏引导语和快捷触发用语')
    for field, limit in [(NAMES, 8), (TIPS, 15)]:
        values = doc[field]
        if not isinstance(values, list) or len(values) != 5:
            raise ValueError(f'{field} 需要恰好 5 条')
        seen = set()
        for i, value in enumerate(values, 1):
            check_text(value, limit, f'{field}第 {i} 条')
            key = ''.join(c for c in unicodedata.normalize('NFKC',value).casefold() if c.isalnum())
            if key in seen:
                raise ValueError(f'{field}第 {i} 条与前面的候选重复')
            seen.add(key)
    check_text(doc[INTRO], 50, INTRO)
    triggers = doc[KEYS]
    if not isinstance(triggers, dict):
        raise ValueError('快捷触发用语必须按 GIF 文件名逐一填写')
    missing = expected[KEYS].keys() - triggers.keys()
    extra = triggers.keys() - expected[KEYS].keys()
    if missing or extra:
        raise ValueError(f'快捷触发用语与已审 GIF 不符，缺少 {sorted(missing)}，多余 {sorted(extra)}')
    warnings = []
    seen = {}
    for i, name in enumerate(expected[KEYS], 1):
        term = triggers[name]
        check_text(term, 4, f'第 {i} 枚「{name}」的快捷触发用语')
        if not term.isalnum():
            raise ValueError(f'第 {i} 枚触发语请只写一个能直接输入的短语，不加标点或空格')
        key = unicodedata.normalize('NFKC',term).casefold()
        if key in seen:
            warnings.append(f'请复核第 {seen[key]} 和 {i} 枚触发语均为「{term}」，优先用不同说法')
        seen[key] = i
    return warnings


def render(path, gifs):
    if not path.is_file() or path.is_symlink():
        raise ValueError('配图工作稿缺少上架文案.json，请按本套已审 GIF 填写')
    doc = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_object)
    warnings = validate(doc, gifs)
    names = list(template(gifs)[KEYS])
    sections = [
        ('专辑名称推荐', [(f'{i:02}',v) for i,v in enumerate(doc[NAMES],1)]),
        (INTRO, [('',doc[INTRO])]),
        (TIPS, [(f'{i:02}',v) for i,v in enumerate(doc[TIPS],1)]),
        (KEYS, [(f'{i:02}　{name}',doc[KEYS][name]) for i,name in enumerate(names,1)]),
    ]
    text, blocks = [], []
    for heading,rows in sections:
        text.append('【'+heading+'】')
        lines = []
        for label,value in rows:
            text.append((label+'\t' if label else '')+value)
            lines.append(f'<div><small>{html.escape(label)}</small><strong>{html.escape(value)}</strong>'
                         f'<button type="button">复制</button></div>')
        text.append('')
        blocks.append(f'<section><h3>{heading}</h3>{"".join(lines)}</section>')
    page = '''<style>
#album{margin-top:28px}#album section{border-radius:14px;background:#fff;padding:12px 18px;margin:12px 0}
#album h3{margin:0 0 10px;color:#155b42}#album div{display:flex;align-items:center;gap:12px;
padding:9px 0;border-top:1px solid #eee;overflow-wrap:anywhere}
#album small{color:#786654;flex:0 1 auto}#album strong{margin-right:auto;user-select:all}
#album button{background:#e4f4e8;color:#184c38;border:0;padding:6px 10px;border-radius:8px;
white-space:nowrap;cursor:pointer;font:inherit;font-size:13px}
</style><aside id="album"><h2>上架文案</h2>''' + ''.join(blocks) + '''</aside>
<script>
for(const button of document.querySelectorAll('#album button')){
 button.onclick=async()=>{
 const v=button.previousElementSibling;
 try{await navigator.clipboard.writeText(v.textContent);button.textContent='已复制'}
 catch{const r=document.createRange();r.selectNodeContents(v);const s=window.getSelection();
 s.removeAllRanges();s.addRange(r);button.textContent='请手动复制'}
 setTimeout(()=>{button.textContent='复制'},2000)
 };
}
</script>'''
    return '\n'.join(text), page, warnings


def check_package(folder, gifs):
    text, page, warnings = render(folder/INPUT,gifs)
    path = folder/OUTPUT
    if not path.is_file() or path.is_symlink() or path.read_text(encoding='utf-8') != text:
        raise ValueError('上架文案.txt 缺失或和已校验的文案不一致，请重新打包')
    return page


def final_copy(root, data, stage, gifs):
    """在替换任何定稿之前检查文案，保护用户另行编辑的副本。"""
    version = root/data['steps'][2]['dir']
    if not (version/INPUT).exists() and not data['steps'][2].get('album'):
        print('旧版送审记录未包含上架文案，可用 album.py supplement 单独补齐。')
        return None
    check_package(version,gifs)
    content = (version/OUTPUT).read_bytes()
    dest = root/OUTPUT
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        raise ValueError('上架文案.txt 路径已被占用')
    if dest.exists():
        old = dest.read_bytes()
        if old != content and hashlib.sha256(old).hexdigest() != data.get('delivery',{}).get('copy_sha256'):
            raise ValueError('已保留手动修改的上架文案.txt，请先核对后再导出')
    path = stage/OUTPUT
    path.write_bytes(content)
    return path


def main():
    from review import verify, STATE
    from deliver import source_files
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path)
    p.add_argument('action',choices=['template','check','supplement'])
    p.add_argument('file',type=Path,help='工作区内的上架文案.json')
    a=p.parse_args()
    root=a.project.resolve()
    data=json.loads((root/STATE).read_text(encoding='utf-8'))
    if any(step['state']!='approved' for step in data['steps'][:2]):
        p.error('静态和 GIF 均确认后才开始写上架文案')
    verify(root,data)
    gifs=source_files(root,data,1)
    if a.action=='template':
        path=a.file.resolve()
        if root not in path.parents or any((root/s['dir']).resolve() in path.parents for s in data['steps'] if 'dir' in s):
            p.error('模板须放在项目内的工作区，避开送审版本')
        path.parent.mkdir(exist_ok=True,parents=True)
        with path.open('x',encoding='utf-8') as f:
            json.dump(template(gifs),f,ensure_ascii=False,indent=2)
            f.write('\n')
        print(path)
        return
    text,_,warnings=render(a.file,gifs)
    print(text,*warnings,sep='\n')
    if a.action=='supplement':
        row=data['steps'][2]
        if row['state']!='approved' or row.get('album') or (root/row['dir']/INPUT).exists():
            p.error('只给已经三步通过且未带文案的旧版补交。新版请随配图打包。')
        with (root/OUTPUT).open('x',encoding='utf-8') as f:
            f.write(text)
        print(root/OUTPUT)


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise SystemExit(str(exc))
