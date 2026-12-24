# 糯团团表情包 · NTT sticker pack 2.3.0

给 Codex 一个主题，沿用糯团团原始形象制作表情包。**只需确认两次，先看整套静态 PNG，再看整套循环 GIF。** 动图通过后，Codex 会制作 5 张上传配图和上架文案。质检通过就直接交付 **定稿表情** 文件夹和 **上架文案.txt**。

**[下载 v2.3.0 安装包](https://github.com/tong0665/ntt-sticker-pack/raw/refs/heads/main/downloads/NTT-sticker-pack-v2.3.0.zip)**　·　[安装到 Codex](#安装到-codex)　·　[开始制作](#开始制作)　·　[安装与使用说明](./安装与使用.txt)

[![糯团团 2.3.0 使用指南 · 两次审核、逐帧检查与定稿交付](./ntt-sticker-pack/assets/quick-start.png)](./00-糯团团使用指南.png)

## 安装到 Codex

在要安装或更新的那台电脑上，打开 Codex，把这段话直接发给它。首次安装和从原版 v1.0、v1.1、v2.0.0、v2.0.1、v2.1.0、v2.2.0 升级都可以用。

```text
请从 https://github.com/tong0665/ntt-sticker-pack 下载 README 顶部的最新安装包，解压到临时目录，运行解压目录的 install.py --upgrade，安装或更新 $ntt-sticker-pack。保留旧版备份和本地自定义内容，不动现有表情项目。按 files.json 核验已安装文件，检查 Python、Pillow 和 FFmpeg，并告诉我实际安装的版本和路径。
```

完成后重启 Codex，打开新对话，继续使用 `$ntt-sticker-pack`。当前版本为 **2.3.0**。每台电脑各自安装一次，GitHub 上的更新不会自动改动本机文件。

<details>
<summary>手动安装、备份与依赖</summary>

[下载安装包](https://github.com/tong0665/ntt-sticker-pack/raw/refs/heads/main/downloads/NTT-sticker-pack-v2.3.0.zip) 并解压。打开包含 `install.py`、`files.json`、`files-v1.1.json`、`files-v2.0.json`、`files-v2.0.1.json`、`files-v2.1.0.json`、`files-v2.2.0.json` 和 `ntt-sticker-pack/` 的仓库根目录，按系统运行一条命令。

| 系统 | 首次安装或更新 |
| --- | --- |
| Windows | `py -3 install.py --upgrade` |
| macOS / Linux | `python3 install.py --upgrade` |

安装位置默认为用户主目录下的 `.codex/skills/ntt-sticker-pack/`。设置过 `CODEX_HOME` 时使用该目录下的 `skills/`。升级会先校验源文件和旧版，在同一 Codex 主目录下的 `skill-backups/` 保留旧版。重复安装同一版本会跳过复制。若受管理的旧文件有自定义改动，安装器会停止并保留原件，请先核对差异。

- 安装和审核需要 Python 3.9 或以上。图片处理、打包和质检需要 Pillow 10 或以上。
- 绘图使用 Codex 的图像生成功能，GIF 编码使用命令行可用的 FFmpeg。
- 中文识别可用 macOS Vision 和 clang，或装有简体中文语言包的 Tesseract。缺少 OCR 时会标明待看图的项目，需要逐字复核。

</details>

## 开始制作

```text
$ntt-sticker-pack 做一套糯团团的周末露营表情包
```

| 阶段 | 默认交付内容 | 你可以这样回复 |
| --- | --- | --- |
| ① 静态 PNG | 两张九宫格，共 18 枚，附编号和台词 | 静态通过，开始做动图 |
| ② 循环 GIF | 240 × 240 像素，透明底，3 像素白边，无限循环 | 动图通过，做 5 张配图 |
| ③ 配图和上架文案 | 横幅、赞赏引导、赞赏致谢、封面、聊天图及四类上架文案 | 无需回复，质检通过即交付 |

每步都有可离线打开的网页预览和单图 ZIP。配图另附聊天图对照页，方便在深浅底和小尺寸下看辨识度。最终由你自行上传。

交付后也能局部返修。可以说「第二页第 5 格改成‘明天再说’，其他不动」或「只改第 5 张聊天图」。改动静态或动图时，受影响的静态或动图会整套重新送审。只改配图或文案时，校验后直接更新定稿，旧版留档。

## 关键帧与逐帧对照

动图先画起势、蓄力、峰值和回程，按接触点补过渡。手脚和道具分开运动，头身、五官比例保持稳定。静态和动图都检查耳根、脸缘、爪底、腹线和道具交界，同一条边只描一次。[查看具体画法和验收细节](./ntt-sticker-pack/references/motion.md)。

第二步打包时自动生成离线的 **逐帧对照.html**。左侧为已通过的静态稿，右侧按实际时长播放 GIF 解码帧。可以点缩略图暂停、逐帧跨过首尾、切换深浅底、放大或用半速和四分之一速查看。黄色标记提示可疑跳变或单帧闪回。形体走样、重复线条仍需逐帧目检。送审前还要在原速下检查整套循环。

## 上架文案与定稿目录

配图预览页可以逐条复制以下文案。比如「再睡五分钟」这张表情，可以用「再睡会」触发。每套结合当期画面重新写，同时交付一份纯文本。

| 交付项目 | 默认数量 | 每项上限 |
| --- | --- | --- |
| 表情专辑名称推荐 | 5 个 | 8 字 |
| 专辑简介 | 1 段 | 50 字 |
| 赞赏引导语 | 5 句 | 15 字 |
| 口语化快捷触发用语 | 18 条，每枚 GIF 对应一条 | 4 字 |

[查看文案写作与检查方式](./ntt-sticker-pack/references/album.md)。只改文字可以说「把第 4 条赞赏引导语写得俏皮些，图片和其他文案不动」。

配图和文案质检通过后，在系列项目根目录直接打开这两项。

```text
上架文案.txt
定稿表情/
├── GIF/    18 张单枚 GIF 动图
└── 配图/    5 张上传配图
```

默认制作 18 枚，明确指定其他数量时触发语也按本期数量一一对应。预览、质检、提示词和压缩包留在定稿文件夹外。

## 设计与质检

- [三视图和表情动作板](./ntt-sticker-pack/assets/model-sheet.png) 辅助统一角色形象。[聊天文案](./ntt-sticker-pack/references/copy.md) 按场景选句并比对历史台词。
- [静态图工具](./ntt-sticker-pack/references/static.md) 可辅助切图、纯色去底和补白边，OCR 提示疑似错字。[12 种动作节奏](./ntt-sticker-pack/references/actions.md) 配合循环、跳帧和边缘检查。
- [局部返修与交付](./ntt-sticker-pack/references/review.md) 锁定未改动的单图。每步都核对编号、数量、文件规格、重复画面和 ZIP 内容。
- [聊天图设计](./ntt-sticker-pack/references/promo.md) 用轮廓、主题色和动作区分系列。把本期和历史头像混排，在 50 像素深浅底和 32 像素下看能否认出本期。

[![六种聊天图辨识设计示例](./ntt-sticker-pack/assets/chat-examples.png)](./ntt-sticker-pack/assets/chat-examples.png)

## 换电脑继续旧系列

技能安装只包含通用工具和参考素材。要继续制作，请另行复制相关系列的整个项目目录，保留 `NTT-review.json` 和各版稿件。要跨系列比对台词和聊天图，请把这些项目放在同一个父目录下。

旧项目若已确认静态和动图，且配图和文案在旧版中待审，可以直接说「检查并导出这个系列的定稿」。Codex 会核对现有文件，缺文案时先补齐，保留原有审核记录。

[三视图和聊天图绘制说明](./v2参考图提示词.md) · [使用指南绘制说明](./使用图解绘制提示词.md)
