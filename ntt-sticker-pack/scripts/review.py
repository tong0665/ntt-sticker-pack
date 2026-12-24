#!/usr/bin/env python3
"""Review static artwork and GIFs. Record automatic delivery separately from user decisions."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
sys.dont_write_bytecode = True
import tempfile
import unicodedata

STAGES = ("static", "gif", "promo")
LABELS = ("静态 PNG", "循环 GIF", "5 张配图")
STATE = "NTT-review.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(root, name):
    folder = (root / name).resolve()
    require(root in folder.parents and folder.is_dir(), "请使用项目内独立的版本子目录。")
    files = []
    for p in folder.rglob("*"):
        rel = p.relative_to(folder)
        if any(part.startswith(".") or part == "__MACOSX" for part in rel.parts) or p.name in ("Thumbs.db", "desktop.ini"):
            continue
        require(not p.is_symlink(), "请移除版本目录中的符号链接。")
        if p.is_file():
            sha = hashlib.sha256()
            with p.open("rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    sha.update(block)
            files.append((unicodedata.normalize("NFC", rel.as_posix()), sha.hexdigest()))
    require(files, "待审目录为空。")
    return hashlib.sha256(json.dumps(sorted(files)).encode()).hexdigest()


def current(data):
    for i, row in enumerate(data["steps"]):
        # Older projects may have an actual user approval for the promo stage.
        if row["state"] != "approved" and not (i == 2 and row["state"] == "finalized"):
            return i
    return 3


def versions(data, stage):
    """Most recent first, including versions from before automatic delivery."""
    return (e for e in reversed(data["history"])
            if e.get("stage") == stage and e["action"] in ("submit", "finalize"))


def verify(root, data, end=3):
    for i, row in enumerate(data["steps"][:end]):
        if row["state"] != "draft":
            msg = f'{LABELS[i]} v{row["version"]} 的文件有变动，请核对或用 revise {STAGES[i]} 返修。'
            try:
                actual = digest(root, row["dir"])
            except (OSError, ValueError) as e:
                raise ValueError(msg) from e
            require(actual == row["sha256"], msg)


def display(data):
    print(f'{data["title"]} · {data["count"]} 枚')
    for idx, (label, row) in enumerate(zip(LABELS, data["steps"])):
        tags = {"draft": "未送审", "pending": "待用户审核", "approved": "用户已通过"}
        if idx == 2:
            tags.update(draft="待打包", pending="旧版待导出", finalized="已自动定稿")
        tag = tags[row["state"]]
        if idx == 2 and (row.get('album') or row['state'] == 'draft'):
            label += '与上架文案'
        print(f'{label} v{row["version"]}  {tag}  {row.get("dir","")}')
    i = current(data)
    if i == 3:
        print("静态和动图已确认，配图制作完成。可用 export 核对或恢复定稿。")
    elif i == 2 and data["steps"][i]["state"] == "pending":
        print("旧版配图和文案可用 export 直接定稿。缺少文案时，用 revise promo --copy-only 补齐后打包。")
    elif data["steps"][i]["state"] == "pending":
        print(f"停止制作，等待用户审核 {LABELS[i]}。")
    else:
        print("请制作配图和上架文案，打包校验后自动定稿。" if i == 2 else f"当前只可制作 {LABELS[i]}。")
        if data["steps"][i].get("only")==[]:
            print("只改上架文案，五张配图保持原样")
        if data["steps"][i].get("only"):
            print("只改以下序号",data["steps"][i]["only"])
        history = [e for e in reversed(data["history"]) if e.get("stage") == STAGES[i]]
        if history and history[0]["action"] == "revise":
            print("本次返修要求", history[0]["note"])
        previous = next((e["folder"] for e in versions(data, STAGES[i])), None)
        if previous:
            print("上一版目录", previous)


def parser():
    p = argparse.ArgumentParser(description="糯团团逐版审核记录。项目目录后接子命令。")
    p.add_argument("project", type=Path)
    cmd = p.add_subparsers(dest="cmd", required=True)
    init = cmd.add_parser("init")
    init.add_argument("title")
    init.add_argument("--count", type=int, default=18)
    cmd.add_parser("status")
    cmd.add_parser("export", help="重建定稿，或直接交付已打包并送审的旧版配图和文案")
    for k in ("submit", "approve", "revise"):
        q = cmd.add_parser(k)
        q.add_argument("stage", choices=STAGES if k == "revise" else STAGES[:2])
        if k == "submit":
            q.add_argument("folder", help="相对项目根目录的本次版本目录")
        elif k == "approve":
            q.add_argument("version", type=int, help="本次送审版号，如 2")
            q.add_argument("--reply", required=True, help="用户明确确认该版的原话")
        else:
            revision=q.add_mutually_exclusive_group()
            revision.add_argument("--copy-only",action="store_true",help="只改上架文案，锁定五张配图")
            revision.add_argument("--only", type=int, nargs="+", help="只允许改变的整套序号，配图用 1 至 5")
            q.add_argument("--note", required=True, help="返修说明")
    return p


def record_version(root, data, i, folder):
    """Register a checked package in memory. The caller commits the log after a successful write."""
    from quality import validate_submit
    row = data["steps"][i]
    require(i == current(data) and row["state"] == "draft", "只能打包当前草稿。变更请走 revise。")
    mark = digest(root, folder)
    rel = folder.relative_to(root)
    for event in data["history"]:
        if event["action"] in ("submit", "finalize"):
            past = Path(event["folder"])
            require(rel != past and past not in rel.parents and rel not in past.parents, "请使用独立的新版本目录，保留旧稿。")
    if i == 1:
        from motion_batch import check_submission
        check_submission(root, data, folder)
    validate_submit(root, data, i, folder)
    row.update(dir=rel.as_posix(), sha256=mark)
    if i == 2:
        row.update(state="finalized", album=True)
    else:
        row.update(state="pending")
    record_package_event(data, i)


def record_package_event(data, i):
    row = data["steps"][i]
    data["history"].append(dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                action="finalize" if i == 2 else "submit", stage=STAGES[i],
                                version=row["version"], folder=row["dir"], sha256=row["sha256"]))


def run(a):
    root = a.project.resolve()
    state = root / STATE
    if a.cmd == "init":
        require(a.count > 0 and a.title.strip(), "请输入系列名和正数数量。")
        root.mkdir(parents=True, exist_ok=True)
        require(not state.exists(), "项目已有审核记录，请先查 status。")
        data = dict(title=a.title, count=a.count, steps=[dict(state="draft", version=1) for _ in STAGES], history=[])
    else:
        data = json.loads(state.read_text(encoding="utf-8"))
        if a.cmd == "status":
            verify(root, data)
            display(data)
            return
        if a.cmd == 'export':
            from deliver import export_final, print_delivery
            export_final(root,data)
            print_delivery(root,data)
            return
        i = STAGES.index(a.stage)
        row = data["steps"][i]
        require(i <= current(data), "上一阶段尚未通过审核，不能跳步。")
        verify(root, data, i if a.cmd == "revise" else 3)
        if a.cmd == "revise":
            require(a.note.strip() and row["state"] != "draft", "请注明返修原因。未送审的草稿可直接修改。")
            limit=5 if i==2 else data['count']
            if a.only and not all(1<=n<=limit for n in a.only):
                raise ValueError('返修序号越界')
            if a.copy_only:
                require(i==2, "--copy-only 仅适用于上架文案")
                a.only=[]
            if a.only is not None:
                verify(root,data,i+1)
            for j in range(i, 3):
                old = data["steps"][j]
                data["steps"][j] = dict(state="draft", version=old["version"] + int(old["state"] != "draft"))
            if a.only is not None:
                data["steps"][i]["only"]=sorted(set(a.only))
        elif a.cmd == "submit":
            record_version(root, data, i, (root / a.folder).resolve())
            save(state, data)
            display(data)
            return
        elif a.cmd == "approve":
            require(row["state"] == "pending" and row["version"] == a.version, "只能确认当前待审版，请先查 status。")
            require(a.reply.strip(), "须有用户本次明确确认的原话。")
            row.update(state="approved")
    event = dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"), action=a.cmd)
    if a.cmd != "init":
        event.update(stage=a.stage, version=row["version"])
        if a.cmd == "approve":
            event.update(reply=a.reply.strip())
        if a.cmd == "revise":
            event.update(note=a.note.strip(), only=a.only)
    data["history"].append(event)
    save(state,data)
    display(data)


def save(state,data):
    with tempfile.NamedTemporaryFile(dir=state.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    os.replace(tmp.name, state)


if __name__ == "__main__":
    try:
        run(parser().parse_args())
    except (ValueError, OSError, KeyError, IndexError, TypeError, ImportError) as e:
        sys.exit(f"审核记录未更新。{e}")
