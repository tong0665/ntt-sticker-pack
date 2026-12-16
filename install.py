#!/usr/bin/env python3
"""Install NTT sticker pack offline. Opt in to upgrade an unmodified v1.0."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
NAME = "ntt-sticker-pack"
SOURCE = HERE / NAME
GUIDE = "assets/quick-start.png"
V1_SKILL = "9fe8af429c1bacf720bfb79189d509aa2844884738c347a70862ce130d26b8cb"
V1_MANIFEST = "4ca403f36d95d33f5e382205f903dd6c1aa48209a3d6a2ecaa56d7f667c9af78"


def verify(folder, manifest):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError(f"找不到完整的技能目录 {folder}")
    for rel, digest in manifest.items():
        parts = PurePosixPath(rel).parts
        if not parts or any(p in (".", "..", "/") or "\\" in p or ":" in p for p in parts):
            raise ValueError("文件清单路径无效。")
        path = folder
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"不能安装符号链接 {path}")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"文件缺失或已变更，请核对 {path}")


def upgrade(target, manifest):
    # Removing the guide and restoring the old entry point must exactly recreate v1.0.
    old = manifest.copy()
    old.pop(GUIDE)
    old["SKILL.md"] = V1_SKILL
    if hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest() != V1_MANIFEST:
        raise ValueError("仅支持从 v1.0 升级图解和使用说明。")
    verify(target, old)
    guide = target / GUIDE
    if guide.is_symlink() or guide.exists():
        raise ValueError(f"图解路径已被占用，已保留原文件 {guide}")
    with tempfile.TemporaryDirectory(dir=target, prefix=".ntt-update-") as stage:
        staged = Path(stage)
        (staged / "assets").mkdir()
        for rel in ("SKILL.md", GUIDE):
            shutil.copyfile(SOURCE / rel, staged / rel)
        verify(staged, {p: manifest[p] for p in ("SKILL.md", GUIDE)})
        verify(target, old)
        # Exclusive create protects a guide independently added by the user.
        with guide.open("xb") as out:
            out.write((staged / GUIDE).read_bytes())
        try:
            verify(target, {"SKILL.md": V1_SKILL, GUIDE: manifest[GUIDE]})
            os.replace(staged / "SKILL.md", target / "SKILL.md")
        except (ValueError, OSError):
            if not guide.is_symlink() and guide.read_bytes() == (staged / GUIDE).read_bytes():
                guide.unlink()
            raise
    verify(target, manifest)
    print("已将 NTT sticker pack 从 v1.0 升级到 v1.1。", target)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--upgrade", action="store_true", help="仅升级未修改的 v1.0 版本")
    args = parser.parse_args()
    manifest = json.loads((HERE / "files.json").read_text(encoding="utf-8"))
    if not {"SKILL.md", GUIDE, "assets/nuotuantuan-original.png", "agents/openai.yaml"} <= manifest.keys():
        raise ValueError("安装清单缺少必需文件。")
    verify(SOURCE, manifest)
    root = Path(os.getenv("CODEX_HOME") or (Path.home() / ".codex")).expanduser().resolve() / "skills"
    target = root / NAME
    if target.exists() or target.is_symlink():
        try:
            verify(target, manifest)
        except ValueError as exc:
            if args.upgrade:
                return upgrade(target, manifest)
            raise ValueError(f"已保留现有技能 {target}。若要升级未修改的 v1.0，请加 --upgrade。") from exc
        print("相同版本已安装，无需重复复制。", target)
        return
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".ntt-install-") as stage:
        out = Path(stage) / NAME
        for rel in manifest:
            dest = out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / rel, dest)
        verify(out, manifest)
        if target.exists() or target.is_symlink():
            raise ValueError("目标目录已存在，已停止安装。")
        out.rename(target)
    print(f"已安装 NTT sticker pack 到 {target}")
    print("重启 Codex 后，在新对话中输入 $ntt-sticker-pack 和主题。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError) as exc:
        sys.exit(f"安装未完成。{exc}")
