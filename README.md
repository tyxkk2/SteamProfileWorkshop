# SteamProfileWorkshop

SteamProfileWorkshop（`spw`）把 MP4 或 GIF 制作为 Steam“我的创意工坊展柜”使用的五格动画包。它会使用同一条时间轴生成五片，输出标准 GIF、可选的 Steam 长图副本，并生成可复查的 `manifest.json`。

这个项目只负责离线制作和检查文件，不会登录 Steam、读取 Cookie 或自动上传。

## 当前规则摘要

以下规则最后核验于 **2026-07**：

- Steam 受限账号不能提升个人资料等级、提交 Workshop 内容或公开 Artwork；账号需要先解除受限状态。参见 [Steam 受限用户账号说明](https://help.steampowered.com/en/faqs/view/71D3-35C2-AD96-AA3A)。
- 第一个个人资料展柜在 Steam 等级 10 解锁。参见 [Steam 集换式卡牌 FAQ](https://steamcommunity.com/tradingcards/faq)。
- 基础“我的创意工坊展柜”一行展示五项；当前 Steam 样式按五个等宽列布局。
- 当前上传页列出 JPG、PNG 和 GIF，并显示单文件不能超过 5 MB。本项目只输出 GIF。
- Steam 没有公开要求源文件必须是 120px、126px 或 150px；这些是不同社区制作流程采用的画布方案。
- `0x3B → 0x21` 是社区仍在使用的长图 workaround，不是 Valve 公布的 GIF 标准或稳定 API。

Steam 可以随时修改上传校验和展柜样式。因此 `READY` 表示文件通过本地规则检查，不代表 Steam 账号资格、内容合规性、上传成功或访客可见性已经得到验证。

## 安装

需要 Python 3.11 或 3.12。项目通过 `imageio-ffmpeg` 使用随包提供的 FFmpeg，不要求手动安装系统 FFmpeg。

```bash
uv sync --locked --python 3.12
```

可选彩色日志：

```bash
uv sync --locked --extra color
```

## 快速开始

使用默认的 `community-150` 布局：

```bash
uv run spw build ./data/1.mp4 -o ./output/1-community-150
```

也可以直接处理 GIF。默认会保留 GIF 自带的逐帧时序：

```bash
uv run spw build /path/to/input.gif -o ./output/input
```

查看所有布局或检查已有输出包：

```bash
uv run spw layouts
uv run spw inspect ./output/1-community-150
```

不使用 `spw` 控制台入口时，也可以运行：

```bash
uv run python -m steam_profile_workshop build ./data/1.mp4 \
  -o ./output/1-community-150
```

## 四种布局

| 布局 | 归一化画布 | 五片裁剪 | 建议用途 |
| --- | ---: | --- | --- |
| `community-150` | 750px | 连续 `5 × 150px` | 默认；当前社区工具最常见的简单方案 |
| `compact-120` | 600px | 连续 `5 × 120px` | 实验性；降低分辨率，为帧率和体积留出空间 |
| `exact-gap` | 626px | `5 × 122px`，跳过四段 4px | 实验性；模拟桌面端格间距，上传后需要目视验证 |
| `legacy-126` | 630px | 连续 `5 × 126px` | 兼容本项目旧版本和已有素材 |

布局只决定宽度和横向裁剪。默认 `--height auto` 会保持源素材宽高比；Steam 没有 430px 或 600px 的公开硬性高度要求。

`compact-120` 来自当前桌面五格展示的实测工作流，不表示 Valve 公布了 120px 原生规格。它会产生实验性警告；上传后仍需检查缩放、接缝和访客视角。对于 16:9 输入，它会生成约 600×338 的总画布。可以用相同的 25 FPS 制作严格对比：

```bash
uv run spw build ./data/1.mp4 -o ./output/1-community-150-25fps \
  --layout community-150 --fps 25
uv run spw build ./data/1.mp4 -o ./output/1-compact-120-25fps \
  --layout compact-120 --fps 25
```

指定固定高度时，可以选择填充方式：

```bash
uv run spw build ./data/1.mp4 -o ./output/1-contain --height 430 --fit contain
uv run spw build ./data/1.mp4 -o ./output/1-cover --height 430 --fit cover
uv run spw build ./data/1.mp4 -o ./output/1-stretch --height 430 --fit stretch
```

- `contain`：完整保留画面，空白处透明填充。
- `cover`：铺满目标尺寸，居中裁掉超出区域。
- `stretch`：直接缩放到目标尺寸，可能改变宽高比。

## 时间、优化与大小限制

- MP4 默认转换为 15 FPS，可通过 `--fps` 调整；GIF 的 10ms 时间粒度决定上限为 100 FPS，超过 30 FPS 会给出体积警告。
- GIF 默认保留原始逐帧延时；使用 `--no-preserve-timing` 时按 `--fps` 统一。
- 五片始终共享帧率、帧数、逐帧延时、循环和压缩参数，避免各片独立优化后逐渐失步。
- 默认优化器会尝试共享的色板设置；`--aggressive` 允许更强的统一降级，`--no-optimize` 则只编码一次。

项目按实际字节数分级：

| 每个文件 | 本地结果 | 含义 |
| ---: | --- | --- |
| `≤ 4,950,000` | `READY` | 保守推荐目标 |
| `4,950,001–5,242,879` | `READY WITH WARNING` | 低于社区常用的 5 MiB 边界，但接近限制 |
| `≥ 5,242,880` | `NOT READY` | 达到本项目的排除边界 |

Steam 页面只写“5 MB”，没有公开十进制/二进制及等号边界。`5,242,880` 是项目依据近期社区实践采用的保护值，不应解释为 Valve 的公开承诺。可以降低两个阈值，但硬上限不能调高，且目标必须小于硬上限：

```bash
uv run spw build ./data/1.mp4 -o ./output/1-custom-limit \
  --target-bytes 4800000 --max-bytes 5242880
```

## 标准版与 Steam 版

默认 `--variant both` 同时保留两组文件：

```text
demo_steam/
├── standard/
│   ├── 01.gif
│   ├── 02.gif
│   ├── 03.gif
│   ├── 04.gif
│   └── 05.gif
├── steam/
│   ├── 01.gif
│   ├── 02.gif
│   ├── 03.gif
│   ├── 04.gif
│   └── 05.gif
└── manifest.json
```

- `standard/` 是以标准 GIF Trailer `0x3B` 结尾的有效 GIF，适合预览、归档和再次编辑。
- `steam/` 是由对应标准文件复制后，仅把最后一个字节改为 `0x21` 的上传副本。
- 两组同名文件除最后一个字节外应完全相同；`spw inspect` 会检查这个约束。
- Steam 版在语法上不是完整的标准 GIF。不要把它重新送入图片编辑器或后续编码步骤；需要修改时始终从标准版或源素材开始。

只生成一组文件：

```bash
uv run spw build /path/to/input.gif -o ./output/input-standard --variant standard
uv run spw build /path/to/input.gif -o ./output/input-steam --variant steam
```

输出目录已存在时，命令默认停止，避免覆盖用户文件。确认目标无误后才能显式替换：

```bash
uv run spw build /path/to/input.gif -o ./output/input --force
```

## 检查报告

每次成功构建都会写入 `manifest.json`，记录：

- 输入摘要和构建规则版本
- 布局、尺寸、时间和优化参数
- 五片的上传顺序、字节数、SHA-256、帧数、循环和尾字节
- 每个文件及整个包的 `READY` 状态与警告

重新检查不会修改文件：

```bash
uv run spw inspect ./output/1-community-150
uv run spw inspect ./output/1-community-150 --json
```

终端报告会列出文件、尺寸、帧数、精确字节数、尾字节和状态。文件顺序固定为 `01.gif` 到 `05.gif`，对应展柜从左到右。

## 人工上传清单

上传仍应由账号所有者在自己的浏览器中完成：

1. 确认账号不是受限账号，并已解锁“我的创意工坊展柜”。
2. 打开 Steam 当前的 Workshop 上传页面，重新核对页面显示的格式与大小要求。
3. 如页面提示，阅读并接受最新的 [Steam Workshop 协议](https://steamcommunity.com/workshop/workshoplegalagreement/)。
4. 依次上传 `01.gif` 到 `05.gif`，不要改变左右顺序。
5. 选择适当的公开可见性，并确认内容符合 Steam 规则、版权及关联游戏要求。
6. 把五项加入“我的创意工坊展柜”，检查动画同步、左右接缝和顺序。
7. 使用退出登录窗口或无痕窗口再次检查访客是否可见。

不要把 Steam 密码、Cookie 或 Session ID 提交给本工具。社区使用的 App 480、控制台脚本和长图技巧都不是本项目能够保证稳定的 Valve API。

### 生成低风险冒烟素材

仓库提供一个确定性的 750×430、约 3 秒测试动画。它包含 1–5 列号、跨列标尺和移动圆点，便于检查顺序、接缝与循环同步：

```bash
uv run python scripts/create_steam_smoke.py /tmp/steam-smoke.gif
uv run spw build /tmp/steam-smoke.gif -o /tmp/steam-smoke-bundle
uv run spw inspect /tmp/steam-smoke-bundle
```

确认五片都明显低于大小限制后，再按前述清单手工上传 `steam/01.gif` 至 `steam/05.gif`。这个冒烟只验证正常小文件，不用于探测服务端的 5 MB 精确边界。

## 常见问题

### 为什么默认是 150px，而不是 120px 或 126px？

150px 是当前社区制作工具常用的源切片宽度，能保留更高的源信息量。Steam 页面最终仍会通过 CSS 缩放显示。`compact-120` 可用于测试接近桌面展示宽度的低分辨率方案，旧素材则可以继续使用 `legacy-126`。

### 为什么标准版能打开，Steam 版在编辑器中报错？

Steam 版故意把标准结束字节 `0x3B` 改成了 `0x21`。这是非官方长图 workaround 的预期副作用，不代表标准版损坏。

### `READY` 为什么仍可能上传失败？

本地检查无法判断账号等级、Workshop 协议状态、服务端临时校验、内容审核或展示可见性。Steam 规则发生变化时，应以登录后的当前上传页面为准。

## 开发

```bash
uv sync --locked --extra dev
uv run pytest
uv run ruff check src tests scripts
```

CI 会在 Ubuntu 上使用 Python 3.11 和 3.12 运行测试。
