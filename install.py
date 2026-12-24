#!/usr/bin/env python3
"""Install NTT sticker pack offline, with backup on upgrades from v1.0 through v2.3.0."""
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
VERSION = "2.4.0"
UPGRADES = "v1.0、v1.1、v2.0.0、v2.0.1、v2.1.0、v2.2.0（两种图解）或 v2.3.0"
SOURCE = HERE / NAME
GUIDE = "assets/quick-start.png"
V1_SKILL = "9fe8af429c1bacf720bfb79189d509aa2844884738c347a70862ce130d26b8cb"
V1_MANIFEST = "4ca403f36d95d33f5e382205f903dd6c1aa48209a3d6a2ecaa56d7f667c9af78"
EARLY_GUIDE = "4bab42555741d39cb8b88d95515c472bf0ab1deb1e7ae125203e52c3c518f7c6"
EARLY_MANIFEST = "60ffa19950ef8bc5ad050e8c913c0bae310b76ef3cf75b4191eb93cf2401e8db"
LEGACY = {
    "v1.1": "88820ae5ef5bb4d402ec1e3830476cd9df49c9e3d4413c16831778f6b4955c86",
    "v2.0": "ab51efae2e5dc320a1a56f14eb733b3f94da179286273c2363a5744f66391b1e",
    "v2.0.1": "b3951f2d5df6e4fbf0cca8024727f4aefe18a6003fbf0e057ba93220191e12d7",
    "v2.1.0": "32202829e5dc8b4fb9ecb28d33ceba60420b3d6eafc5f1b239e0b095dc7a3213",
    "v2.2.0": "f9d6329f55823774efe0cd1aebc99d0f5f7dd0845d18e816bf31e1a93333021b",
    "v2.3.0": "f37bfbd3ba0c0974782365eda6af426bbcda6fc88e9b9e9b94d273b30d17019c",
}


def verify(folder, manifest):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError(f"找不到完整的技能目录 {folder}")
    for rel, digest in manifest.items():
        parts = PurePosixPath(rel).parts
        if not parts or PurePosixPath(rel).is_absolute() or any(p in (".", "..") or "\\" in p or ":" in p for p in parts):
            raise ValueError("文件清单路径无效。")
        path = folder
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"不能安装符号链接 {path}")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"文件缺失或已变更，请核对 {path}")


def legacy_manifest(skill_digest, guide_digest):
    for version, expected in reversed(LEGACY.items()):
        old = json.loads((HERE / f"files-{version}.json").read_text(encoding="utf-8"))
        if hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest() != expected:
            raise ValueError(f"{version} 旧版本清单不匹配。")
        # Reconstruct only the two known variants, always from the pinned old bundle.
        if version == "v1.1" and skill_digest == V1_SKILL:
            old.pop(GUIDE)
            old["SKILL.md"] = V1_SKILL
            expected = V1_MANIFEST
        elif version == "v2.2.0" and guide_digest == EARLY_GUIDE:
            old[GUIDE] = EARLY_GUIDE
            expected = EARLY_MANIFEST
        if old["SKILL.md"] != skill_digest:
            continue
        if hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest() != expected:
            raise ValueError("旧版本清单不匹配。")
        return old
    raise ValueError("旧版 SKILL.md 已修改或版本未知，已保留原目录。")


def upgrade(target, manifest):
    if target.is_symlink() or any(p.is_symlink() for p in target.rglob("*")):
        raise ValueError("已保留包含符号链接的旧目录。")
    skill_digest = hashlib.sha256((target / "SKILL.md").read_bytes()).hexdigest()
    guide = target / GUIDE
    guide_digest = hashlib.sha256(guide.read_bytes()).hexdigest() if guide.is_file() else None
    old = legacy_manifest(skill_digest, guide_digest)
    verify(target, old)
    for name in manifest.keys() - old.keys():
        if (target / name).exists():
            raise ValueError("新文件路径已被占用，保留旧版。"+name)
    backups = target.parent.parent / "skill-backups"
    if backups.is_symlink():
        raise ValueError("备份目录不能是符号链接。")
    backups.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".ntt-update-") as tmp:
        staged = Path(tmp) / NAME
        shutil.copytree(target, staged)
        for name in manifest:
            dest = staged / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, dest)
        verify(staged,manifest)
        verify(target,old)
        backup = Path(tempfile.mkdtemp(dir=backups,prefix=f"ntt-before-v{VERSION}-")) / NAME
        target.rename(backup)
        try:
            verify(backup, old)
            staged.rename(target)
            verify(target,manifest)
        except (OSError,ValueError):
            if target.exists() and not staged.exists():
                target.rename(staged)
            backup.rename(target)
            raise
    print(f"已升级至 NTT sticker pack v{VERSION}。",target)
    print("旧版保留于",backup)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--upgrade", action="store_true", help=f"仅升级未修改的 {UPGRADES}")
    args = parser.parse_args()
    manifest = json.loads((HERE / "files.json").read_text(encoding="utf-8"))
    required = {
        "SKILL.md", GUIDE, "assets/nuotuantuan-original.png", "agents/openai.yaml",
        "scripts/deliver.py", "scripts/review.py", "assets/chat-examples.png",
        "scripts/album.py", "references/album.md", "scripts/motion_review.py",
        "assets/motion-review.html", "scripts/motion_engine.py", "scripts/motion_batch.py",
        "references/engine.md", "references/batch.md", "scripts/encode_gif.py", "scripts/check_media.py",
    }
    if not required <= manifest.keys():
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
            raise ValueError(f"已保留现有技能 {target}。若要升级未修改的 {UPGRADES}，请加 --upgrade。") from exc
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
    print(f"已安装 NTT sticker pack v{VERSION} 到 {target}")
    print("重启 Codex 后，在新对话中输入 $ntt-sticker-pack 和主题。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError) as exc:
        sys.exit(f"安装未完成。{exc}")
