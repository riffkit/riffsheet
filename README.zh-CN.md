<p align="center"><img src="docs/media/icon_rounded.png" width="96" alt="riffsheet 图标"></p>

<h1 align="center">riffsheet</h1>

<p align="center"><b>给编程 agent 用的视频拆解工具：在你自己的电脑上，让 agent 把一条短视频逐镜头拆开。</b><br>
剪辑点、字幕的出现与消失时间、响度和每个词的时间都是测出来的；其余部分由 agent 看工具排好的图来判断。<br>
你得到一份 riffsheet：视频里发生了什么、为什么能留住观众，以及你复刻自己的版本时必须保留什么。</p>

<p align="center">
<a href="#安装">安装</a> · <a href="#示例">示例</a> · <a href="EVAL.md">准确度</a> · <a href="#它做不到什么">局限</a> · <a href="README.md">English</a>
</p>

<p align="center">免费，MIT 许可，用 Python 和 ffmpeg 离线运行。是一个 agent 技能（skill），适用于 Claude Code、Codex 以及其他能执行命令、能看图片的 agent。<br>
<sub>由 <a href="https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=zh_readme_maker">Riffkit</a> 制作。riffsheet 不需要账号，也不向我们发送任何东西。</sub></p>

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/media/hero_still.png"><img src="docs/media/hero.gif" width="880" alt="我们自己的一条短视频在播放，旁边是它的 riffsheet 随播放逐步填出：测得的镜头切换、闪白、字幕和声音，以及 agent 对每个镜头的判断。"></picture></p>
<p align="center"><sub>我们自己的一条视频，由 riffsheet 拆解。完整结果见 <a href="examples/red-carpet/">examples/red-carpet</a>。</sub></p>

> 本页译自 [README.md](README.md)；两者不一致时以英文版为准。仓库里的其他文档（评测、示例说明、方法和工具手册、更新记录）目前只有英文。riffsheet 经过检查的结果是英文的；你用中文提要求时，agent 会用中文告诉你它看到了什么，你要的话它也会把整份结果写成中文。

## 安装

需要 ffmpeg 7 或更新版本，以及 Python 3.9 或更新版本。要识别说出的话，需要一个语音识别器：工具自带的是可选的 `faster-whisper` 包和它的语音模型。agent 判断一条视频说的话有用、而识别器还没装时，会告诉你装上能多得到什么、要花多少（下载量、磁盘空间、时间、联网），只有你同意才会安装（见[环境要求](#环境要求)）。

技能就是 `skills/riffsheet` 这个文件夹（`SKILL.md`、`scripts/`、`references/`、`schema/`）；下面每种方式都只把这个文件夹放进 agent 的技能文件夹，不带示例及其图片，也不带测试。

**1. 直接告诉你的 agent**（Claude Code、Codex，或任何能执行命令的 agent）：

```text
安装 https://github.com/riffkit/riffsheet 这个 riffsheet 技能，然后逐镜头拆解 ~/Downloads/clip.mp4
```

**2. 或者用 skills 命令行工具**（需要 Node）：`npx skills add riffkit/riffsheet`

**3. 或者在 Claude Code 里作为插件安装：**`claude plugin marketplace add riffkit/riffsheet`，然后 `claude plugin install riffsheet@riffsheet`。

**4. 或者用 git：**把仓库放在任意位置，再把其中的技能文件夹链接进 agent 的技能文件夹：

```bash
git clone https://github.com/riffkit/riffsheet ~/src/riffsheet
mkdir -p ~/.claude/skills && ln -s ~/src/riffsheet/skills/riffsheet ~/.claude/skills/riffsheet   # Claude Code
mkdir -p ~/.agents/skills && ln -s ~/src/riffsheet/skills/riffsheet ~/.agents/skills/riffsheet   # Codex
```

更新用 `git -C ~/src/riffsheet pull`。其他 agent：把仓库放在任意位置，然后对它说「Read skills/riffsheet/SKILL.md in the riffsheet folder and follow it.」

如果你以前用 git 把整个仓库放进了 `~/.claude/skills/riffsheet`，把它移出来，再在原处链接技能文件夹：

```bash
mkdir -p ~/src && mv ~/.claude/skills/riffsheet ~/src/riffsheet && git -C ~/src/riffsheet pull && ln -s ~/src/riffsheet/skills/riffsheet ~/.claude/skills/riffsheet
```

Codex 把 `~/.claude/skills` 换成 `~/.agents/skills`。如果两边都放过，先按上面移走其中一个；另一个就用不着了：把它挪到一边，再在原处链接技能文件夹：`mv ~/.agents/skills/riffsheet ~/riffsheet-old && ln -s ~/src/riffsheet/skills/riffsheet ~/.agents/skills/riffsheet`，确认技能能用之后删掉 `~/riffsheet-old`。

## 试一试

把一个视频文件交给你的 agent，用你自己的话提要求：

```text
逐镜头拆解这条视频：~/Downloads/ad.mp4
这条 TikTok 为什么能火？我想做一条自己的版本。
分析这条 Reel，把每条字幕和它出现的时间列出来。
```

大约 4 到 8 分钟后，你会得到供人阅读的 `riffsheet.md`，以及包含全部数值的 `riffsheet.json`；agent 还会用你的语言告诉你它看到了什么：每个镜头一行大白话、这条视频为什么能留住观众、你的版本必须保留什么。下面节选自示例里的一份 riffsheet，一条 8 秒、用西班牙语说话的视频（这是经过检查的英文版，以下原样引用，“…”处有省略）。看完整的 [`riffsheet.md`](examples/outfit-rules/riffsheet.md) 和它的 [`riffsheet.json`](examples/outfit-rules/riffsheet.json)。

> **8.042 s · 4 shots · one picture at a time · spoken on camera (es) · 5 spoken lines**
>
> Sound and picture (measured times, not what the sound is): 0 of 3 cuts land on a loudness peak or rise (within 0.052 s); about 0.4 would by chance, with 11 peaks and rises in 8.0 s; 4 of 5 caption appearances land on a loudness peak or rise (within 0.052 s); about 0.7 would by chance, with 11 peaks and rises in 8.0 s.
>
> **00:02.4–00:04.1** At 00:02.375 a hard cut (checked on frames: no motion blur, nothing covering the lens, no blended, faded or white frame between) changes her clothes while the static, locked eye-level medium-wide framing and the place hold … She now wears an oversized white crew-neck sweatshirt printed with one large photographic red apple across the front over mid-blue skinny jeans. … The main person says on camera at a measured pace, frowning with the finger raised, “holgado con ajustado, no,”. …
>
> **Keep when remaking.** Does each outfit change at a cut together with its rule label, and does at least one verdict break the run of approvals with a visibly different reaction?

## 示例

两次首跑：完全没见过这个项目的编程 agent，分析我们自己的视频。每个示例都附有 agent 用到的图片、它执行过的命令，以及它没有把握的地方。agent 写下的内容一字未改，只有 red-carpet 的判断文件里有一处时间除外：它指向的那个镜头，工具已经不再算作镜头（见该示例的 README）。

| | |
|---|---|
| <a href="examples/red-carpet/"><img src="docs/media/hero_still.png" width="400" alt="red-carpet 示例中的一帧"></a> | <a href="examples/outfit-rules/"><img src="docs/media/example2_still.png" width="400" alt="outfit-rules 示例中的一帧"></a> |
| **[red-carpet](examples/red-carpet/)**：12 秒，按音乐剪辑，没有人说话。语音识别返回了一句话，后来用两个更大的模型识别，都没有这句；agent 逐帧检查了她的嘴，没有写任何台词。工具找到 3 个镜头，由一处淡入和一处硬切相接；同一机位上的两处闪白帧不开始新镜头。两处镜头切换都落在响度峰值或上升处，而随机情况下约为 0.5 个；两处闪白也都落在上面。 | **[outfit-rules](examples/outfit-rules/)**：8 秒，对着镜头说西班牙语，带字幕。4 个镜头，5 句台词。3 个剪辑点中有 0 个落在响度峰值或上升处，但 5 次字幕出现中有 4 次落在上面。 |

## 你会得到什么

每条视频两个文件，用英文写成：

- `riffsheet.md`：写给人读的视频说明。先讲发生了什么、为什么能留住观众，再按顺序讲每个节拍：画面上有什么、说了什么、这个节拍对观众起什么作用，以及复刻时必须保留什么。
- `riffsheet.json`：完整数据。每句台词及其时间和语速；每条字幕的文字、时间、位置、大小和颜色；每个图形元素的框和时间；人物和物体；每一段带时间码的描述；声音事件落在镜头切换、闪白和字幕出现处的情况；以及每个值的来源。格式见 [`schema/riffsheet.schema.json`](skills/riffsheet/schema/riffsheet.schema.json)。
如果你要整份说明的中文版（或其他语言），agent 会根据经过检查的 `riffsheet.md` 另写 `riffsheet.zh.md`（或 `.es.md`、`.ja.md` 等）：所有时间和数字都不变，台词和画面上的字保留视频本身的语言。

上面引用的那句台词在 `riffsheet.json` 里的样子，包括 agent 对一个听错的词所做的更正：

```json
{"id": "vs3", "time_range": [2.58, 3.96], "text": "holgado con ajustado, no,",
 "mode": "on_camera_dialogue", "speaker": "protagonist",
 "_src": {"time_range": "measured", "text": "measured"},
 "_pace": {"unit": "words", "count": 4, "per_s": 2.9, "band": "measured", "longest_gap_s": 0.14,
           "pauses_over_0_4s": [], "trend": null},
 "_notes": ["transcript 'olvado' -> 'holgado' (seen in a word-for-word caption)"]}
```

## 它如何忠于画面

- **能测的就测。** 剪辑点时间、每条字幕出现的那一帧和消失的那一帧、镜头是否固定，都从画面帧测得；响度、每个词的时间和每句话的语速，从声音测得。
- **每个值都注明来源：** 工具测得、agent 看到、agent 听到（只在它通过工具的听力检查之后）、推断、不确定、agent 用自己的办法确定，或未判断。证据不足以确定一个测量值时，工具不给出这个值，并说明原因。
- **每个细节都指向那一刻的近景。** 关于人物穿戴和手持物、产品或场景的每句描述，都必须指明一张拍到那一刻的大图，否则就要标为不确定；在此之前工具不会生成 riffsheet。工具检查这张图存在、并且拍的是那一刻；文字与图是否相符，由 agent 负责核对。
- **说清楚它判断不了什么。** 语气、放的是哪类音乐，以及画面和测量都无法确定的其他内容，都列为未判断；除非 agent 通过了听力检查、亲耳听到了。
- **说清楚哪一步没有运行，哪些来自别处。** 如果没有装语音识别，或者语音识别出错，riffsheet 会在标题下面那一行的下面写明说出的话没有转写、原因是什么；它不会读起来像一条没人说话的视频。用别的识别器做的转写，以及 agent 用自己的办法确定的事实，都会注明；工具在这条视频上缺了什么，也会列出来。
- **除了 ffmpeg 不用装别的。** 纯 Python，只用标准库。不需要下载模型；语音识别是可选的。
- **解释视频为什么有效。** 逐个节拍说明每一部分对观众起什么作用，并给出复刻时要保住它必须通过的一项检验。

agent 遵循的流程见 [`references/METHOD.md`](skills/riffsheet/references/METHOD.md)；每条命令的说明见 [`references/TOOL.md`](skills/riffsheet/references/TOOL.md)。

## 准确度

两项测试，于 2026-11-27 在 0.1.0 发布之前的开发版本上进行（细节和方法见 [EVAL.md](EVAL.md)）：

| 测量项 | 结果 |
|---|---|
| 十条视频（8 到 45 秒；英语、中文、韩语）里的陈述，由另一个 agent 逐条对照画面帧核查 | 649 条正确，23 条错误，17 处遗漏 |
| 硬切，检查剪辑点的六条视频 | 25 个中找到 24 个，没有误报 |
| 字幕出现与消失时间，两条有逐帧标准答案的视频 | 精确到帧 |
| 一条 10.6 秒、从未参与开发的视频，对照事先从画面帧列出的 137 条事实打分 | 64 条完全说对，36 条部分说对，没有一条说反 |

在 0.1.0 上重新测量：剪辑点检测在这六条视频上仍然找到 25 个硬切中的 24 个，没有误报；在一条 45 秒、同一机位内有 9 处跳切的口播视频上，找到 7 处。做本次发布时这些视频不在手边，所以剪辑点的数字没有在本次发布上重新测量；在测试自己生成的每个片段上，它找到的硬切和跳切与 0.2.0 完全相同，并且不再把同一机位上的闪白算作剪辑点。陈述的统计没有重新测量。在 0.3.2 上，我们用更多视频测了字幕时间：视频是我们自己的，字幕也是自己烧进去的，所以首尾帧都是已知的。框贴近字幕时，245 次出现和消失里有 243 次找到的时间相差不超过一帧；框比字幕高很多时是 225 次。工具还会报出很多并不是新字幕的状态（用这些贴近的框时，有 255 个在字幕一直显示时开始，495 个在没有字幕时开始），所以 agent 仍然要逐个看画面。渐显的字幕找到得更少，哪怕框里没有别的东西（111 次出现找到 70 次）；框里还有一行像水印那样一直显示的文字时，找到得更少，字幕消失也会漏得更多（[EVAL.md](EVAL.md#measured-on-032)）。核查用的 agent 与写作的 agent 是同一类模型，声音没有打分，十条视频是很小的样本。

## 它做不到什么

- **自己听。** 工具测量响度、词的时间，以及声音事件落在镜头切换、闪白和字幕出现处的情况，但说不出那是什么声音。大多数 agent 也听不了，这时音乐、语气和音效都标为未判断。模型能接收声音的 agent 可以听：先通过工具的听力检查（一个声音念出六个随机数字，由工具判对错），之后它说出那是什么声音，并标为 agent 听到。听力检查我们用一个由脚本驱动、能听的模型验证过；另外，应我们邀请，有人用模型能接收声音的编程 agent，在 red-carpet 视频上把整条路跑过一次（[#11](https://github.com/riffkit/riffsheet/issues/11)）。它第一次就通过了听力检查。测试者随后只把声音给这个 agent 的模型听，它没有再提到之前对着闪光画面写下的相机快门声，对人群的声音也不确定。另外，我们自己用两个更大的语音识别模型核对，不给任何提示，两个都一字不差地识别出了 agent 听到的较长那句唱词。agent 可能把画面让人想到的声音当成听到的声音，所以它说听到了什么，只是它的说法，不是测量结果；这类说法有多准确，还没有打分。没人说话时语音识别也可能返回文字：识别器自己估计可能不是说话的文字，工具会标出来，agent 检查嘴型后把它们放到一边（见 red-carpet 示例）。没被标出的文字也可能是音乐。没有语音识别时，就完全没有台词。
- **自己读文字。** 工具找出字幕以及字幕何时变化；文字由 agent 从图片上读出。画面基本不动时，工具常常分不清字幕和它后面的画面：这时它会说明找常驻字幕的检测没有覆盖哪几秒、字幕样式为什么测不出来，agent 给出自己的判断并注明。
- **抓到每一处剪辑。** 同一机位内的跳切，要在一帧之内有十分之一以上的画面变化、且颜色保持一致才会被找到：在一条 45 秒的口播视频上找到 9 处中的 7 处（在 0.1.0 上测得）。更小的跳切会提示 agent 判断，或者找不到，藏在闪白下面的跳切也是这样；在同一背景上淡入另一套衣服、另一个人或另一个物体检测不到；缓慢的叠化可能漏掉。闪白只有在整个变化持续两到三帧时，才能和换画面区分开；更长的会算作镜头切换。全部已知局限见 [`references/TOOL.md`](skills/riffsheet/references/TOOL.md)。
- **处理好长视频。** 它为一分钟以内的片段设计，在 8 到 45 秒的片段上测试过。更长的视频照样能跑，但总览图的间隔会拉大；超过三分钟时，工具会提示哪些步骤会慢。
- **从链接下载视频。** 请给它视频文件。
- **检查 agent 用你的语言告诉你的内容。** 不管你用什么语言提要求，工具检查的 riffsheet 都是英文的。agent 用你的语言写的说明，以及你要的译本，都是它自己写的，工具不检查；和 `riffsheet.md` 不一致时，以 `riffsheet.md` 为准。视频本身可以是任何语言：台词和画面上的字照原样保留。

## 时间和成本

工具本身处理一条短片只要几秒钟，大部分时间花在 agent 上：在 0.1.0 上做的五次首跑（8 到 45 秒，包括这两个示例），每次都在没有人帮助的情况下用大约 4 到 8 分钟完成；两个示例各用了大约 40 条命令、打开大约 20 张图片。这几次没有逐条给陈述打分。agent 的用量主要来自它打开的图片和步骤数，所以流程会把命令和图片合并成尽量少的步骤；工具还会打印每张图片的尺寸和估计的 token 数。

## 从 riffsheet 到你自己的版本

riffsheet 告诉你每个节拍起什么作用、你的版本必须保留什么。字幕、卡片、图形、节奏和剪辑，都可以根据测得的时间、框和颜色，用代码（ffmpeg、脚本）或视频编辑软件重建。人物、场景和产品的画面却不行：它需要摄像机，或者视频模型。

[Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=zh_readme_footage) 根据你的原视频生成这些画面，可以免费开始。你把视频文件或 TikTok 链接交给 Riffkit，它会自己分析视频，包括声音。Swap（替换）保留镜头，换掉镜头里的人或物；Adapt（改编）保留视频有效的地方，讲一个新故事。Riffkit 自己的技能会告诉 agent 如何配合 riffsheet 使用它。

两个示例用 Swap 复刻后的样子：

| | |
|---|---|
| <img src="docs/media/swap_anime.jpg" width="400" alt="red-carpet 视频与同样镜头的手绘动画版本"> | <img src="docs/media/swap_background.jpg" width="400" alt="outfit-rules 视频与海滨木栈道上的版本"> |
| [red-carpet](examples/red-carpet/) 的手绘动画版。这个版本我们只有对比图，因此不对它做任何测量上的说法。 | [outfit-rules](examples/outfit-rules/) 搬到海滨木栈道上。用 riffsheet 测量：3 个剪辑点中有 2 个、10 个字幕出现与消失时间中有 7 个与原片落在同一帧，其余都只差一帧（[对照表](examples/outfit-rules/#from-the-sheet-to-your-own-version)）。 |

Swap 还能换的其他东西，例如外套的颜色，或者同时换衣服和场景：

<p align="center"><img src="docs/media/more_swaps.jpg" width="880" alt="更多 Swap 结果：换了颜色的外套；换了衣服也换了地点"></p>

## 隐私

工具本身不联网（你要求下载语音模型时除外），不需要账号，也不向我们发送任何东西；视频、图片和结果都留在你选定的文件夹里。你的 agent 向它自己的模型服务商发送什么，以及它提议使用的其他任何东西，是你和 agent 之间的事，agent 问你时会说明。

## 常见问题

**能离线用吗？** 工具能：装好可选的语音识别之后，它不再联网。你的 agent 仍然要和它自己的模型服务商通信。

**支持哪些 agent？** 任何能执行 shell 命令、能打开图片的 agent：Claude Code 和 Codex 会把它识别为技能；其他 agent 可以让它去读 `skills/riffsheet/SKILL.md`。

**能直接给链接吗？** 不能。请自己下载视频，把文件交给 agent。

**能用它把一条视频原样搬运吗？** 它的用途正好相反：它告诉你一条视频为什么有效、每个节拍做了什么，让你用自己的人物、产品和故事做出你自己的版本，而不是一个复制品。

**riffsheet 是谁做的？** Riffkit 团队。Riffkit 是一项付费服务，可以免费开始，它根据你给的视频生成新的视频画面。riffsheet 与它相互独立：在你的电脑上运行，不需要账号，也不向我们发送任何东西。MIT 许可允许你把它用于任何用途。

## 环境要求

- ffmpeg 和 ffprobe，版本 7 或更新，编译时带 freetype（每张图上的标注要用它的 `drawtext` 滤镜），放在 `PATH` 上。Linux 上用你的包管理器（Debian 和 Ubuntu 的 ffmpeg 都带）。macOS 上 Homebrew 的 `ffmpeg` formula 不带：请安装 `ffmpeg-full`。Homebrew 不把它放进自己的 `bin` 文件夹（keg-only），所以要把它的 `bin` 文件夹放到 `PATH` 最前面，第二行就是把这一步写进 macOS 的 shell（zsh）的启动文件；然后打开一个新终端，重新启动你的 agent：
  ```
  brew install ffmpeg-full
  echo 'export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"' >> ~/.zshrc
  ```
- Python 3.9 或更新版本。工具本身只用标准库。
- 识别说出的话（可选）：一份带词时间的转写。工具自带的做法是 `faster-whisper` 包和它的 `small` 语音模型；agent 也可以用别的识别器，或者用你提供的同样格式的转写，riffsheet 会写明转写是怎么来的。在技能文件夹里运行 `python3 -I scripts/riffsheet.py check`，它会告诉你它们在不在这台电脑上、要花多少（包约 64 MB 下载、占 207 MB 磁盘，在 macOS 上测得；模型 486 MB，只下载一次），并打印把它们装进单独虚拟环境 `~/.riffsheet/venv` 的命令（不改动系统自带的 Python），以及删除它们的命令。工具从不自行下载模型：`transcribe` 只有加上 `--download` 才会下载，存在通常的 Hugging Face 缓存里。agent 在做这些之前会先问你。没有语音识别时，分析照样覆盖所有画面内容，并写明说出的话没有转写。

检查安装：进入技能文件夹（仓库里的 `skills/riffsheet`），运行 `python3 -I scripts/riffsheet.py check`。测试在仓库里，不在技能文件夹里：从仓库根目录运行 `RIFFSHEET_REQUIRE_FFMPEG=1 python3 -B -m unittest`（测试会用 ffmpeg 自己生成测试片段；见 [CONTRIBUTING.md](CONTRIBUTING.md)）。

## 参与贡献与许可

读错的内容和 bug 请提到 [Issues](../../issues/new/choose)：有一个模板用于报告 riffsheet 里某句话错了，一个用于报告 bug 或安装问题，还有一个用于报告工具缺了什么（你或 agent 需要什么、改用了什么）。如何运行测试、修改需要遵守的规则见 [CONTRIBUTING.md](CONTRIBUTING.md)；改动记录见 [CHANGELOG.md](CHANGELOG.md)。

如果 riffsheet 对你有用，在 GitHub 上点个星，能让更多人找到它。

MIT。见 [`LICENSE`](LICENSE)。
