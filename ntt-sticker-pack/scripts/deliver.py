#!/usr/bin/env python3
"""打包静态和动图供审核。配图与上架文案校验成功后直接交付。"""
import argparse
import hashlib
import album
import base64
import html
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from history import check_lines, prior_lines, comparison, read_icon
from quality import inspect_set, proof, verify_zip, locked_files, manifest, previous
from review import STATE, LABELS, STAGES, verify, current, digest, record_version, record_package_event, save

DIRS=('01-静态','02-动图','03-配图')


def preview(data,idx,files,phrases,copy_page=""):
    title=html.escape(data['title'])
    version=data['steps'][idx]['version']
    cards=[]
    for k,f in files.items():
        if idx==2:
            name=('详情页横幅','赞赏引导','赞赏致谢','表情封面','聊天图')[k-1]
        else:
            name=phrases[k-1] if phrases else f.stem
        label=f'{k:02}　'+html.escape(name or '无字')
        fmt='jpeg' if f.suffix.lower() in ('.jpg','.jpeg') else f.suffix[1:].lower()
        url='data:image/'+fmt+';base64,'+base64.b64encode(f.read_bytes()).decode('ascii')
        cards.append(f'<a download="{html.escape(f.name)}" href="{url}"><figure><img alt="{label}" src="{url}"></figure><span>{label}</span></a>')
    review_link='<a href="逐帧对照.html">逐帧对照与慢放</a>　' if idx==1 else ''
    size=320 if idx==2 else 240
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · {LABELS[idx]}</title>
<style>
*{{box-sizing:border-box}}body{{max-width:1040px;margin:4vh auto;padding:0 4%;background:#f6f4ef;color:#36251e;font:15px/1.6 system-ui}}
h1{{font-size:clamp(24px,4vw,38px);margin:0}}header{{margin:16px 0 24px}}label{{cursor:pointer;margin-left:8px}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,{size+20}px),1fr));gap:14px}}
a{{background:white;color:inherit;border-radius:16px;overflow:hidden;text-decoration:none;text-align:center}}
a:hover{{outline:2px solid #bd8656}}figure{{margin:0;height:{size+14}px;display:grid;place-items:center}}
img{{max-width:100%;max-height:{size}px}}span{{display:block;padding:12px;overflow-wrap:anywhere}}
#dark:checked~main figure{{background:#24252c}}#small:checked~main img{{max-width:96px;max-height:96px}}
#small:checked~main figure{{height:108px}}#small:checked~main{{grid-template-columns:repeat(auto-fit,minmax(132px,1fr))}}
</style><h1>{title}</h1><header>{LABELS[idx]} · v{version} · {len(files)} 张　点图保存单张</header>
{review_link}<input id="dark" type="checkbox"><label for="dark">深色底</label>　<input id="small" type="checkbox"><label for="small">缩小查看</label>
<p></p><main>{''.join(cards)}</main>{copy_page}</html>'''


def build(root,mode,work):
    root,work=root.resolve(),work.resolve()
    data=json.loads((root/STATE).read_text(encoding='utf-8'))
    idx=STAGES.index(mode)
    row=data['steps'][idx]
    if idx!=current(data) or row['state']!='draft':
        raise ValueError('只能整理当前阶段的工作稿。已定稿的内容请先用 revise 返修。')
    verify(root,data)
    target=root/DIRS[idx]/('v'+str(row['version']))
    if (target.exists() or target.is_symlink() or target.parent.is_symlink()
            or work==root or root not in work.parents or work in target.parents or target in work.parents):
        raise ValueError('须使用项目内独立工作目录，且版本目录须未被占用。')
    only=row.get('only')
    if (not (work/'成品').is_dir() and only!=[]) or work.is_symlink():
        raise ValueError('工作稿缺少「成品」子目录')
    if any(p.is_symlink() for p in work.rglob('*')):
        raise ValueError('工作稿不能包含符号链接')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)/'new'
        stage.mkdir()
        for name in ('成品','资料'):
            if (work/name).is_dir():
                shutil.copytree(work/name,stage/name,ignore=shutil.ignore_patterns('.*','Thumbs.db','desktop.ini'))
        if idx==0:
            shutil.copyfile(work/'台词.txt',stage/'台词.txt')
        (stage/'成品').mkdir(exist_ok=True)
        locked=locked_files(root,data,mode,only)
        for k,f in locked.items():
            dest=stage/'成品'/f.name
            if not dest.exists():
                shutil.copyfile(f,dest)
        motion={}
        files,report,phrases,archive=inspect_set(root,data,idx,stage,motion=motion)
        if idx==0:
            prior=prior_lines(root.parent,root)
            report+=['','文案比对 · 历史 '+str(len(prior))+' 条']+check_lines(phrases,prior)
            report+=['','图片文字比对']+proof(list(files.values()),phrases)
        if idx==1:
            from motion_review import PAGE, make_page
            (stage/PAGE).write_text(make_page(data,files,source_files(root,data,0),motion=motion),encoding='utf-8')
            report+=['','逐帧对照.html · 帧号从 00 起。请复核所有帧的轮廓、五官、接触点和首尾衔接，深浅底各播放至少两轮。跳变提示无法判定形体与重线。']
        copy_page=''
        if idx==2:
            draft=work/album.INPUT
            if only:
                old=previous(root,data,mode)/album.INPUT
                if old.is_file():
                    if draft.exists() and draft.read_bytes()!=old.read_bytes():
                        raise ValueError('只返修配图时保留原上架文案')
                    draft=old
            if not draft.is_file():
                raise ValueError('第三步还需填写上架文案.json，请按已审动图生成模板并写好四类文案。')
            shutil.copyfile(draft,stage/album.INPUT)
            gifs=source_files(root,data,1)
            text,copy_page,notes=album.render(stage/album.INPUT,gifs)
            (stage/album.OUTPUT).write_text(text,encoding='utf-8')
            report.append(f'上架文案已核对 · 5 个专辑名 · 1 段简介 · 5 句赞赏引导语 · {len(gifs)} 条快捷触发用语')
            report.extend(notes)
            report.append(f'已读取 {len(archive)} 张历史聊天图，须目检缩略图辨识度。')
            (stage/'聊天图对照.html').write_text(comparison(data['title'],read_icon(files[5]),archive),encoding='utf-8')
        if locked:
            report.append(f'已逐字节核对 {len(locked)} 个锁定文件。')
        (stage/'预览.html').write_text(preview(data,idx,files,phrases,copy_page),encoding='utf-8')
        (stage/'质检.txt').write_text('\n'.join(report)+'\n',encoding='utf-8')
        with zipfile.ZipFile(stage/'上传.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
            for f in files.values():
                z.write(f,f.name)
        verify_zip(stage/'上传.zip',files)
        if target.exists():
            raise ValueError('输出目录已存在')
        stage.rename(target)
        if idx == 2:
            try:
                record_version(root, data, idx, target)
                export_final(root, data)
            except Exception:
                # Only undo our own new package. Keep the work folder available for retry.
                target.rename(stage)
                raise
    if idx == 2:
        print_delivery(root, data)
        print('配图与文案已自动定稿。预览和质检保存在',target)
    else:
        print('已整理，尚未送审。请看质检、预览及实图后再 submit。',target)
    print('\n'.join(s for s in report if any(w in s for w in ('复核','相同','相近','待看图','疑似','不可用'))))


def source_files(root,data,idx):
    row=data['steps'][idx]
    folder=(root/row['dir']).resolve()
    if root not in folder.parents:
        raise ValueError('版本路径不在当前项目内')
    mode=STAGES[idx]
    if (folder/'成品').is_dir():
        return manifest(folder/'成品',mode,data['count'],root=root)[0]
    # 兼容 v1 的「上传配图」「单图」「GIF」「单枚GIF」等命名，不把预览或关键帧复制进来。
    candidates=[]
    for sub in folder.iterdir():
        if not sub.is_dir() or sub.is_symlink():
            continue
        if idx==1 and not any(f.suffix.lower()=='.gif' for f in sub.iterdir()):
            continue
        try:
            candidates.append(manifest(sub,mode,data['count'],root=root)[0])
        except (ValueError,OSError):
            continue
    if len(candidates)!=1:
        raise ValueError(f'{LABELS[idx]} 无法唯一确定完整单图目录，请核对当前版数量、编号和规格。')
    return candidates[0]


def export_final(root,data):
    row=data['steps'][2]
    if current(data)==2 and row['state']=='pending':
        # A legacy submitted package already passed full validation. Its sealed comparison
        # page can refer to a historical icon library different from today's workspace.
        verify(root,data)
        version=root/row['dir']
        if not (version/album.INPUT).is_file():
            raise ValueError('旧版缺少文案，请用 revise promo --copy-only 补齐后打包。')
        verify_zip(version/'上传.zip',source_files(root,data,2))
        row.update(state='finalized',album=True)
        record_package_event(data,2)
    if current(data)!=3:
        raise ValueError('请先确认静态和动图，并完成配图与上架文案打包。')
    verify(root,data)
    dest=root/'定稿表情'
    if dest.is_symlink():
        raise ValueError('定稿路径被符号链接占用')
    with tempfile.TemporaryDirectory(dir=root,prefix='.ntt-final-') as temp:
        new=Path(temp)/'定稿表情'
        refs={}
        for i,name in ((1,'GIF'),(2,'配图')):
            batch=source_files(root,data,i)
            if i==1:
                gifs=batch
            sub=new/name
            sub.mkdir(parents=True)
            for f in batch.values():
                target=sub/f.name
                shutil.copyfile(f,target)
                if target.read_bytes()!=f.read_bytes():
                    raise ValueError('复制后校验失败 '+f.name)
                refs[target.relative_to(new)]=f
        if len(refs)!=data['count']+5:
            raise ValueError('定稿数量不符')
        mark=digest(root,new.relative_to(root))
        copy_file=album.final_copy(root,data,Path(temp),gifs)
        delivery=dict(sha256=mark)
        text_dest=root/album.OUTPUT
        old_text=Path(temp)/'原文案.txt'
        if copy_file:
            delivery['copy_sha256']=hashlib.sha256(copy_file.read_bytes()).hexdigest()
            if text_dest.exists():
                shutil.copyfile(text_dest,old_text)
        same=False
        backup=None
        if dest.exists():
            if not dest.is_dir():
                raise ValueError('定稿路径已被占用')
            existing=digest(root,dest.name)
            if existing==mark and {p.relative_to(dest) for p in dest.rglob('*') if p.is_file() and p.name!='.DS_Store'}==set(refs) and {p.relative_to(dest) for p in dest.rglob('*') if p.is_dir()}=={Path('GIF'),Path('配图')}:
                same=True
            elif existing!=data.get('delivery',{}).get('sha256'):
                raise ValueError('已保留同名目录。请先核对其中的外部更改，不能覆盖。')
            else:
                archive=root/'历史定稿'
                if archive.is_symlink():
                    raise ValueError('请检查历史定稿路径')
                archive.mkdir(exist_ok=True)
                backup=Path(tempfile.mkdtemp(dir=archive,prefix=existing[:12]+'-'))/'定稿表情'
                dest.rename(backup)
        replaced=False
        text_replaced=False
        try:
            if not same:
                new.rename(dest)
                replaced=True
            if copy_file:
                copy_file.replace(text_dest)
                text_replaced=True
            data['delivery']=delivery
            save(root/STATE,data)
        except Exception:
            if text_replaced:
                if old_text.exists():
                    old_text.replace(text_dest)
                else:
                    text_dest.unlink()
            if replaced:
                dest.rename(new)
            if backup:
                backup.rename(dest)
            raise


def print_delivery(root, data):
    if 'copy_sha256' in data['delivery']:
        print('已核对上架文案',root/album.OUTPUT)
    print(f"已核对定稿 · GIF {data['count']} 张 · 配图 5 张",root/'定稿表情')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path)
    p.add_argument('stage',choices=STAGES)
    p.add_argument('work',type=Path,help='本项目内含「成品」及「资料」子目录的工作稿')
    a=p.parse_args()
    try:
        build(a.project.resolve(),a.stage,a.work.resolve())
    except (OSError,ValueError,KeyError,TypeError) as e:
        p.error(str(e))
