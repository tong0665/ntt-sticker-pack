#!/usr/bin/env python3
"""把已完成绘制与描边的单枚连续帧编码为无限循环 GIF。仅使用 Python 标准库和 FFmpeg。"""
import argparse
import struct
import subprocess
import sys
from pathlib import Path


# 在 FFmpeg 的 16×16 全局色表中，单独为白边留出第 254 号颜色，255 用于透明。
PALETTE = (
    "split[a][b];[a]palettegen=max_colors=255:reserve_transparent=1:"
    "transparency_color=white,drawbox=x=14:y=15:w=1:h=1:color=white:t=fill[p];"
    "[b][p]paletteuse=dither=none:alpha_threshold=128"
)


def read_frames(folder):
    files = [p for p in folder.iterdir()
             if not p.name.startswith(".") and p.suffix.lower() == ".png"]
    if len(files) < 2 or any(not p.stem.isdecimal() for p in files):
        raise ValueError("请提供完整的连续动画序列，文件名使用 0000.png、0001.png 等纯数字。")
    files.sort(key=lambda p: int(p.stem))
    first = int(files[0].stem)
    frames = []
    for i, p in enumerate(files, first):
        if int(p.stem) != i:
            raise ValueError(f"{p.name} 前后序号有缺帧或重复，预期序号为 {i}。")
        data = p.read_bytes()
        if (len(data) < 33 or not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
                or struct.unpack_from(">II", data, 16) != (240, 240)
                or (data[25] not in (4, 6) and b"tRNS" not in data.split(b"IDAT", 1)[0])):
            raise ValueError(f"{p.name} 必须为 240×240 透明 PNG。")
        frames.append(data)
    if all(f == frames[0] for f in frames):
        raise ValueError("全部帧完全相同，请先渲染动画。")
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int, default=20, help="默认 20 帧/秒")
    args = parser.parse_args()
    if not 1 <= args.fps <= 50:
        parser.error("请选择 1 至 50 的整数帧率。")
    if args.output.suffix.lower() != ".gif" or args.output.exists():
        parser.error("请指定一个尚未存在的 .gif 输出路径。")
    try:
        frames = read_frames(args.frames_dir)
        if len(frames) < args.fps / 2:
            print("提示：循环短于半秒，请核实已渲染全部中间帧。", file=sys.stderr)
        # 关闭差分帧，逐帧整幅清屏，避免上一帧的轮廓残留。
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "image2pipe",
               "-framerate", str(args.fps), "-c:v", "png", "-i", "pipe:0",
               "-filter_complex", PALETTE, "-gifflags", "0", "-loop", "0", "-f", "gif", "pipe:1"]
        gif = subprocess.run(cmd, input=b"".join(frames), stdout=subprocess.PIPE, check=True).stdout
        if not gif.startswith(b"GIF89a") or not gif.endswith(b";"):
            raise ValueError("FFmpeg 未输出完整 GIF。")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as out:
            out.write(gif)
        print(f"{args.output} · {len(frames)} 帧 · {args.fps} fps · {len(gif)} bytes")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
