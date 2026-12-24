#!/usr/bin/env python3
"""处理一页九宫格、单张或等尺寸连续帧。保留原件，拒绝覆盖，优先使用真实透明度。"""
import argparse
import statistics
import tempfile
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps


def key_background(src, tol):
    im = src.convert('RGBA')
    alpha = im.getchannel('A')
    if alpha.getextrema()[0] < 16:
        return im
    if tol is None:
        raise ValueError('没有透明底。纯色背景可加 --matte 18 仅去掉外部连通底。')
    rgb = im.convert('RGB')
    w,h = im.size
    samples = [rgb.getpixel((x,y)) for x in (0,w-1) for y in (0,h-1)]
    bg = tuple(int(statistics.median(c)) for c in zip(*samples))
    r,g,b = ImageChops.difference(rgb,Image.new('RGB', im.size, bg)).split()
    dist = ImageChops.lighter(ImageChops.lighter(r,g),b)
    mask = dist.point(lambda x: 255 if x <= tol else 0)
    if any(mask.getpixel((x,y)) == 0 for x in (0,w-1) for y in (0,h-1)):
        raise ValueError('边角不一致，请检查跨格、渐变或伪透明底。')
    # 只有从画布外部可达的底色会移除。闭合描边包围的白色身体保持实心。
    flood = ImageOps.expand(mask,1,255)
    ImageDraw.floodfill(flood,(0,0),128)
    bgmask = flood.crop((1,1,w+1,h+1)).point(lambda p: 0 if p == 128 else 255)
    im.putalpha(ImageChops.darker(bgmask,alpha))
    return im


def edges(bits):
    n = len(bits)
    cuts = [0]
    for i in (1,2):
        target = round(i*n/3)
        radius = max(2, n//25)
        runs, start = [], None
        for pos in range(target-radius, target+radius+1):
            if not bits[pos] and start is None:
                start = pos
            if start is not None and (bits[pos] or pos == target+radius):
                if pos-start >= 3:
                    runs.append((start,pos))
                start = None
        if not runs:
            raise ValueError(f'第 {i} 条分隔线无连续透明间隔，可能跨格。请修正母图或单独绘制。')
        start,end = min(runs,key=lambda r:abs((r[0]+r[1])/2-target))
        cuts.append((start+end)//2)
    return cuts+[n]


def mask(im):
    return im.getchannel('A').point(lambda a: 255 if a >= 24 else 0)


def cells(im, count):
    xs,ys = map(edges,mask(im).getprojection())
    for k in range(9):
        y,x = divmod(k,3)
        tile = im.crop((xs[x],ys[y],xs[x+1],ys[y+1]))
        box = mask(tile).getbbox()
        if k >= count:
            if box:
                raise ValueError(f'计划留空的第 {k+1} 格有内容。')
            continue
        if not box or min(box[0],box[1],tile.width-box[2],tile.height-box[3]) < 1:
            raise ValueError(f'第 {k+1} 格为空或触边。')
        yield tile


def _outside(mask):
    """由 0/255 二值图求与外部四连通的透明区。每次填一段连续空白。"""
    padded = ImageOps.expand(mask, 1)
    width = padded.width
    pixels = bytearray(padded.tobytes())
    stack = [0]
    while stack:
        seed = stack.pop()
        if pixels[seed]:
            continue
        row = seed // width * width
        left = max(row, pixels.rfind(255, row, seed) + 1)
        right = pixels.find(255, seed, row + width)
        if right < 0:
            right = row + width
        pixels[left:right] = b'\x80' * (right - left)
        # 只检查正上方和正下方相交的区间。斜向接触不能穿透封闭轮廓。
        for step in (-width, width):
            start, end = left + step, right + step
            if start < 0 or end > len(pixels):
                continue
            while start < end:
                hit = pixels.find(0, start, end)
                if hit < 0:
                    break
                stack.append(hit)
                wall = pixels.find(255, hit, end)
                if wall < 0:
                    break
                start = wall + 1
    filled = Image.frombytes('L', padded.size, bytes(pixels))
    return filled.crop((1, 1, mask.width+1, mask.height+1)).point(lambda p: 255 if p == 128 else 0)


def outline(im, radius):
    if radius == 0:
        return im
    a = im.getchannel('A').point(lambda x: 255 if x >= 128 else 0)
    # 欧氏圆盘膨胀，零填充，避免环绕到另一边。
    r = radius
    pad = ImageOps.expand(a,r)
    thick = a
    for dy in range(-r,r+1):
        for dx in range(-r,r+1):
            if dx*dx+dy*dy <= r*r:
                thick = ImageChops.lighter(thick,pad.crop((r+dx,r+dy,r+dx+im.width,r+dy+im.height)))
    # 封闭字腔留空
    outside = _outside(a)
    white = Image.new('RGBA',im.size,'white')
    white.putalpha(ImageChops.darker(thick,outside))
    return Image.alpha_composite(white,im)


def border_pixels(im):
    a = im.getchannel('A').point(lambda x: 255 if x >= 128 else 0)
    r,g,b,_ = im.split()
    white = ImageChops.darker(ImageChops.darker(r,g),b).point(lambda x: 255 if x >= 247 else 0)
    coverage = []
    for i in range(4):
        inner = a.filter(ImageFilter.MinFilter(3))
        ring = ImageChops.subtract(a,inner)
        n = ring.histogram()[255]
        coverage.append(round(ImageChops.darker(white,ring).histogram()[255]/max(1,n),2))
        a = inner
    return coverage


def fit(tile, border):
    box = mask(tile).getbbox()
    if not box:
        raise ValueError('空图，检查轮廓和去底结果。')
    small = ImageOps.contain(tile.crop(box),(224,224),Image.Resampling.LANCZOS)
    dst = Image.new('RGBA',(240,240))
    dst.paste(small,((240-small.width)//2,(240-small.height)//2))
    return finish(dst,border)


def finish(im, border):
    if border == 'auto':
        coverage = border_pixels(im)
        existing = next((i for i,v in enumerate(coverage) if v < (.26 if i==2 else .68)),4)
        border = max(0,3-existing)
    result = outline(im,int(border))
    box = mask(result).getbbox()
    if not box or min(box[0],box[1],240-box[2],240-box[3]) < 1:
        raise ValueError('导出后为空或触边。请缩小主体并留出描边空间。')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['grid','single','frames'])
    p.add_argument('source',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--page',type=int,default=1)
    p.add_argument('--count',type=int,default=9)
    p.add_argument('--slot',type=int,default=1)
    p.add_argument('--matte',type=int,help='纯色底的 RGB 容差 0–60')
    p.add_argument('--border',choices=['auto','0','1','2','3'],default='auto')
    a=p.parse_args()
    if not 1<=a.count<=9 or a.page<1 or not 1<=a.slot<=9 or (a.matte is not None and not 0<=a.matte<=60):
        p.error('页码、数量、格号或容差无效')
    if a.out.exists():
        p.error('请使用新的输出目录')
    a.out.parent.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
            out=Path(tmp)/'new'
            out.mkdir()
            if a.mode == 'frames':
                files=sorted(a.source.glob('*.png'),key=lambda f:int(f.stem))
                if len(files)<2 or a.border=='auto':
                    raise ValueError('序列至少两帧，--border 请指定全组统一补的白边宽度 0–3。')
                for n,src in enumerate(files,int(files[0].stem)):
                    with Image.open(src) as f:
                        if f.size!=(240,240) or int(src.stem)!=n:
                            raise ValueError('连续帧必须是 240×240 且编号连续')
                        finish(key_background(f,a.matte),a.border).save(out/f'{n:04}.png')
            else:
                with Image.open(a.source) as f:
                    im=key_background(f,a.matte)
                tiles=enumerate(cells(im,a.count)) if a.mode=='grid' else [(a.slot-1,im)]
                for k,tile in tiles:
                    name=f'{a.page:02}-R{k//3+1}C{k%3+1}.png'
                    fit(tile,a.border).save(out/name)
            out.rename(a.out)
        print('已导出',a.out,len(list(a.out.glob('*.png'))),'枚')
    except (ValueError,OSError) as e:
        p.error(str(e))


if __name__=='__main__':
    main()
