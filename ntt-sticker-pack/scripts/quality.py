"""送审和打包共用的检查。"""
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from check_media import inspect_cached, number, PROMO
from history import icons, read_icon, conflict, lines, clean
from review import versions


def ocr(files):
    def run(cmd):
        return subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              check=True,timeout=120,encoding='utf-8').stdout
    errors=[]
    if sys.platform=='darwin' and shutil.which('clang'):
        try:
            with tempfile.TemporaryDirectory() as temp:
                executable=Path(temp)/'recognize'
                run(['clang','-fobjc-arc','-framework','Foundation','-framework','Vision',
                     '-framework','ImageIO','-framework','CoreGraphics',
                     Path(__file__).with_name('ocr.m'),'-o',executable])
                result=json.loads(run([executable,*files]))
                if len(result)==len(files):
                    return 'Apple Vision',result
        except (OSError,ValueError,subprocess.SubprocessError) as e:
            errors.append('Vision '+str(getattr(e,'stderr',None) or e)[-350:])
    if shutil.which('tesseract'):
        try:
            return 'Tesseract',[run(['tesseract',p,'stdout','-l','chi_sim','--psm','6']).strip() for p in files]
        except (OSError,subprocess.SubprocessError) as e:
            errors.append('Tesseract '+str(getattr(e,'stderr',None) or e)[-350:])
    return 'OCR 不可用，请逐格目检。'+' '.join(errors),[None]*len(files)


def proof(files, phrases):
    engine,words=ocr(files)
    result=[engine]
    for i,(want,got) in enumerate(zip(phrases,words),1):
        tag='待看图' if got is None else ('识别相符' if clean(want)==clean(got) else '疑似错字或漏字')
        result.append(f'{i:02} {tag}  原文「{want}」  识别「{got or ""}」')
    return result


def key_for(path, mode):
    if mode!='promo':
        return number(path.stem)
    from PIL import Image
    with Image.open(path) as im:
        return list(PROMO).index(im.size)+1


def manifest(directory,mode,count,*,root=None,motion=None):
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError('请把单枚成品放到版本目录下的「成品」子目录，再用 deliver.py 打包。')
    result,seen,report={},{},[]
    for f in sorted(directory.iterdir()):
        if f.name in ('.DS_Store','Thumbs.db','desktop.ini'):
            continue
        if not f.is_file() or f.is_symlink() or f.name.startswith('.') or '\\' in f.name:
            raise ValueError(f'成品目录含额外项目 {f.name}')
        name,info,warnings,digest=inspect_cached(f,mode,root,motion=motion)
        k=list(PROMO.values()).index(name)+1 if mode=='promo' else name
        if k in result:
            raise ValueError(f'重复编号或规格 {name}')
        if digest and digest in seen:
            raise ValueError(f'{f.name} 与 {seen[digest]} 画面相同')
        seen[digest]=f.name
        result[k]=f
        report.append(f'{f.name}  {info}  ' + '  '.join('请复核 '+w for w in warnings))
    expected=set(range(1,(5 if mode=='promo' else count)+1))
    if set(result)!=expected:
        raise ValueError(f'成品编号不全或超出范围。缺少 {sorted(expected-result.keys())}，多余 {sorted(result.keys()-expected)}')
    return dict(sorted(result.items())),report


def previous(root,data,mode):
    last=next(versions(data,mode),None)
    if not last:
        return None
    folder=(root/last['folder']).resolve()
    if root not in folder.parents:
        raise ValueError('历史目录必须位于本项目内')
    return folder


def locked_files(root,data,mode,only):
    if only is None:
        return {}
    old=previous(root,data,mode)
    if not old or not old.is_dir():
        raise ValueError('没有可用的旧版本，请核对返修范围')
    from review import digest
    last=next(versions(data,mode))
    if digest(root,last['folder'])!=last['sha256']:
        raise ValueError('锁定的旧版在返修期间发生了变化，请恢复旧版。')
    candidates=[]
    for sub in old.iterdir():
        if sub.is_symlink() or not sub.is_dir():
            continue
        batch={}
        exts={'static':('.png',),'gif':('.gif',),'promo':('.png','.jpg','.jpeg')}[mode]
        for f in sub.iterdir():
            if not f.is_file() or f.is_symlink() or f.suffix.lower() not in exts:
                continue
            try:
                k=key_for(f,mode)
            except (OSError,ValueError):
                continue
            if k in batch:
                batch={}
                break
            batch[k]=f
        if batch:
            candidates.append((sub.name,batch))
    first=[d for n,d in candidates if n=='成品']
    if first:
        batch=first[0]
    elif len(candidates)==1:
        batch=candidates[0][1]
    else:
        raise ValueError('无法唯一确定旧单图目录，请核实旧版文件')
    return {k:f for k,f in batch.items() if k not in only}


def verify_lock(root,data,mode,only,files,phrases=None):
    if only is None:
        return
    old=locked_files(root,data,mode,only)
    if set(files)-set(only)!=set(old):
        raise ValueError('未指定修改的旧图不完整，无法锁定。')
    for k,f in old.items():
        if f.name!=files[k].name or f.read_bytes()!=files[k].read_bytes():
            raise ValueError(f'第 {k} 项不在返修范围，须保留原文件名和内容')
    if phrases is not None:
        prior=previous(root,data,mode)/'台词.txt'
        if prior.is_file():
            base=lines(prior)
            for k in old:
                if k>len(base) or base[k-1]!=phrases[k-1]:
                    raise ValueError(f'第 {k} 项台词不在返修范围')


def inspect_set(root,data,idx,folder,*,motion=None):
    mode=('static','gif','promo')[idx]
    row=data['steps'][idx]
    count=row.get('count',data['count'])
    files,report=manifest(folder/'成品',mode,count,root=root,motion=motion)
    only=row.get('only')
    phrases=None
    archive=None
    if idx==0:
        phrases=lines(folder/'台词.txt')
        if len(phrases)!=count:
            raise ValueError(f'台词.txt 须逐行给齐 {count} 条，空格写「无字」')
    if idx==2:
        archive=icons(root.parent,root)
        from PIL import Image
        from history import rank
        candidate=read_icon(files[5])
        with Image.open(files[4]) as cover:
            thumb=cover.convert('RGBA').resize((50,50),Image.Resampling.LANCZOS)
        if rank(candidate,[('封面',thumb)])[0][0]<7 and (only is None or 5 in only):
            raise ValueError('聊天图和封面缩略图过近，请独立设计聊天图')
        error=conflict(candidate,archive)
        if error and (only is None or 5 in only):
            raise ValueError(error)
        if error:
            report.append('保留此次未指定修改的旧聊天图。'+error)
    verify_lock(root,data,mode,only,files,phrases)
    return files,report,phrases,archive


def verify_zip(path,files):
    try:
        with zipfile.ZipFile(path) as z:
            if sorted(z.namelist()) != sorted(f.name for f in files.values()):
                raise ValueError('ZIP 文件名或数量与成品目录不一致。')
            for f in files.values():
                if z.getinfo(f.name).file_size!=f.stat().st_size or z.read(f.name)!=f.read_bytes():
                    raise ValueError('ZIP 内文件与原件不符 '+f.name)
    except zipfile.BadZipFile as e:
        raise ValueError('ZIP 损坏。') from e


def validate_submit(root,data,idx,folder):
    motion={}
    files,_,_,archive=inspect_set(root,data,idx,folder,motion=motion)
    verify_zip(folder/'上传.zip',files)
    needed=['预览.html','质检.txt']
    if idx==2:
        needed.append('聊天图对照.html')
    if any(not (folder/n).is_file() or not (folder/n).stat().st_size for n in needed):
        raise ValueError('预览、质检或聊天图对照不完整，请重新打包')
    if idx==2:
        from history import comparison
        actual=(folder/'聊天图对照.html').read_text(encoding='utf-8')
        if actual!=comparison(data['title'],read_icon(files[5]),archive):
            raise ValueError('聊天图对照和当前版本或历史图库不符，请重新打包。')
    from deliver import preview, source_files
    copy_page=''
    if idx==1:
        from motion_review import PAGE, make_page
        page=folder/PAGE
        if not page.is_file() or page.read_text(encoding='utf-8')!=make_page(data,files,source_files(root,data,0),motion=motion):
            raise ValueError('逐帧对照页缺失或与静态稿、GIF 不一致，请从工作稿重新打包。')
    if idx==2:
        import album
        copy_page=album.check_package(folder,source_files(root,data,1))
        only=data["steps"][idx].get("only")
        if only:
            prior=previous(root,data,'promo')/album.INPUT
            if prior.is_file() and prior.read_bytes()!=(folder/album.INPUT).read_bytes():
                raise ValueError("只返修指定配图时须保留上次的上架文案")
    phrases=lines(folder/'台词.txt') if idx==0 else None
    if (folder/'预览.html').read_text(encoding='utf-8')!=preview(data,idx,files,phrases,copy_page):
        raise ValueError('预览和当前成品不符，请从工作稿重打包。')


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description='用系统 OCR 对照静态图和原文，仅输出结果。')
    parser.add_argument('images',type=Path)
    parser.add_argument('text',type=Path)
    args=parser.parse_args()
    try:
        phrases=lines(args.text)
        files,_=manifest(args.images,'static',len(phrases))
        result=proof(list(files.values()),phrases)
        print(*result,sep='\n')
        if result[0].startswith('OCR 不可用'):
            raise SystemExit(2)
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
