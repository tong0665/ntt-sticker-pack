#!/usr/bin/env python3
"""Install NTT sticker pack offline. Upgrade v1.0, v1.1, v2.0.0, v2.0.1 or v2.1.0 to v2.2.0 with a backup."""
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
    if target.is_symlink() or (target / "SKILL.md").is_symlink():
        raise ValueError("已保留包含符号链接的旧目录。")
    skill_digest = hashlib.sha256((target / "SKILL.md").read_bytes()).hexdigest()
    if skill_digest == "8628c2721518349bc32c740179a86c26dfb59f54c9532b5e9c23ed04a1f69365":
        # The first 2.2.0 bundle differs only in the embedded quick-start image.
        old = dict(manifest)
        old[GUIDE] = "4bab42555741d39cb8b88d95515c472bf0ab1deb1e7ae125203e52c3c518f7c6"
        want = "60ffa19950ef8bc5ad050e8c913c0bae310b76ef3cf75b4191eb93cf2401e8db"
    elif skill_digest == "3eeddf1b3f24da305d22e3a50d68639493f2dc0b9dea421391d12fee922cccd0":
        old = json.loads((HERE / "files-v2.1.0.json").read_text(encoding="utf-8"))
        want = "32202829e5dc8b4fb9ecb28d33ceba60420b3d6eafc5f1b239e0b095dc7a3213"
    elif skill_digest == "2109fac1f960c9cd87bdfdbd081db13a854ff0a7ff6a2b6af852a7d35af01c19":
        old = json.loads((HERE / "files-v2.0.1.json").read_text(encoding="utf-8"))
        want = "b3951f2d5df6e4fbf0cca8024727f4aefe18a6003fbf0e057ba93220191e12d7"
    elif (target / "scripts" / "deliver.py").is_file():
        old = json.loads((HERE / "files-v2.0.json").read_text(encoding="utf-8"))
        want = "ab51efae2e5dc320a1a56f14eb733b3f94da179286273c2363a5744f66391b1e"
    else:
        old = json.loads((HERE / "files-v1.1.json").read_text(encoding="utf-8"))
        want = "88820ae5ef5bb4d402ec1e3830476cd9df49c9e3d4413c16831778f6b4955c86"
        if not (target / GUIDE).exists():
            old.pop(GUIDE)
            old["SKILL.md"] = V1_SKILL
            want = V1_MANIFEST
    if hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest() != want:
        raise ValueError("旧版本清单不匹配")
    verify(target,old)
    if any(p.is_symlink() for p in target.rglob("*")):
        raise ValueError("已保留包含符号链接的旧目录。")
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
        backup = Path(tempfile.mkdtemp(dir=backups,prefix="ntt-before-v2.2.0-")) / NAME
        target.rename(backup)
        try:
            staged.rename(target)
            verify(target,manifest)
        except (OSError,ValueError):
            if target.exists() and not staged.exists():
                target.rename(staged)
            backup.rename(target)
            raise
    print("已升级至 NTT sticker pack v2.2.0。",target)
    print("旧版保留于",backup)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--upgrade", action="store_true", help="仅升级未修改的 v1.0、v1.1、v2.0.0、v2.0.1、v2.1.0 或带旧图解的 v2.2.0 版本")
    args = parser.parse_args()
    manifest = json.loads((HERE / "files.json").read_text(encoding="utf-8"))
    required = {
        "SKILL.md", GUIDE, "assets/nuotuantuan-original.png", "agents/openai.yaml",
        "scripts/deliver.py", "scripts/review.py", "assets/chat-examples.png",
        "scripts/album.py", "references/album.md", "scripts/motion_review.py",
        "assets/motion-review.html",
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
            raise ValueError(f"已保留现有技能 {target}。若要升级未修改的 v1.0、v1.1、v2.0.0、v2.0.1、v2.1.0 或带旧图解的 v2.2.0，请加 --upgrade。") from exc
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
    print(f"已安装 NTT sticker pack v2.2.0 到 {target}")
    print("重启 Codex 后，在新对话中输入 $ntt-sticker-pack 和主题。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError) as exc:
        sys.exit(f"安装未完成。{exc}")
