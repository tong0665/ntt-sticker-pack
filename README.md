# 糯团团表情包 · NTT sticker pack

给 Codex 一个主题，就能用内置的糯团团角色原图制作静态表情、循环动图和上传配图。每一步都等你看稿确认后再继续。

**[下载完整技能包（ZIP）](https://github.com/cxt0665-cpu/ntt-sticker-pack/archive/refs/heads/main.zip)**　·　[安装到 Codex](#安装到-codex)　·　[开始制作](#开始制作)　·　[查看原始说明](./安装与使用.txt)

[![糯团团周末露营示例，依次确认静态 PNG、循环 GIF 和 5 张上传配图](./00-糯团团使用指南.png)](./00-糯团团使用指南.png)

## 安装到 Codex

1. [下载 ZIP](https://github.com/cxt0665-cpu/ntt-sticker-pack/archive/refs/heads/main.zip) 并解压。在 Codex 中打开解压后的 `ntt-sticker-pack-main` 文件夹，确认能同时看到 `install.py`、`files.json` 和 `ntt-sticker-pack/`。
2. 把下面这句话发给 Codex。

   ```text
   请用这里的 install.py 安装 NTT sticker pack，并检查制作表情包所需的环境依赖。
   ```

3. 安装完成后，**重启 Codex，打开新对话**。

### 运行环境

技能包已包含角色原图和制作工具，无需另装 `sticker-pack`。

- **绘图**需要 Codex 的图像生成功能。
- **安装脚本、审核和导出工具**需要 Python 3.9 或更高版本。
- **图片质检**还需要 Pillow 10 或更高版本。
- **GIF 编码**需要安装 FFmpeg，并确保能在命令行运行 `ffmpeg`。

<details>
<summary>命令行安装、从 v1.0 升级或手动复制</summary>

在解压后包含 `install.py` 的文件夹中，按系统选择一条命令。只有已安装且未经修改的 v1.0 才需要使用 `--upgrade`。

| 系统 | 首次安装 | 从 v1.0 升级到 v1.1 |
| --- | --- | --- |
| Windows | `py -3 install.py` | `py -3 install.py --upgrade` |
| macOS / Linux | `python3 install.py` | `python3 install.py --upgrade` |

没有 Python 时，可以将内含 `SKILL.md` 的整个 `ntt-sticker-pack` 子文件夹复制到用户主目录下的 `.codex/skills/`。如果设置了 `CODEX_HOME`，请复制到该目录下的 `skills/`。手动复制后也要重启 Codex。使用审核、质检和导出工具前，仍需装好对应的依赖。

</details>

## 开始制作

在新对话中输入下面这句话，把“周末露营”换成你的主题即可。

```text
$ntt-sticker-pack 做一套糯团团的周末露营表情包
```

| 阶段 | 默认交付内容 | 满意后可以这样回复 |
| --- | --- | --- |
| ① 静态 PNG | 两张九宫格，共 18 枚表情 | 静态通过，开始做动图 |
| ② 循环 GIF | 240 × 240 像素，透明底，3 像素白边，无限循环 | 动图通过，做 5 张配图 |
| ③ 上传配图 | 横幅、赞赏引导、赞赏致谢、封面和聊天图 | 配图通过，定稿 |

**只改一格**时，可以直接说「第二页第 5 格改成‘明天再说’，其他不动」。修改后会重新送审。每次确认只对当前版本生效，整套定稿后由你自行上传。

**想再看图解**时，在 Codex 中输入 `$ntt-sticker-pack 给我看使用图解`。

## 换电脑继续旧系列

在新电脑上安装技能后，还要把旧电脑上该系列的**整个项目文件夹**复制过去，保留其中的 `NTT-review.json` 和各版稿件。在 Codex 中打开这个项目文件夹，就能接着上次的审核进度继续制作。
