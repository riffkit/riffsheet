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

<p align="center">想做你自己的版本？<a href="https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=zh_readme_top">Riffkit</a> 根据你的原视频重新生成画面，可以免费开始。</p>
<p align="center"><a href="https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=zh_readme_top"><img src="docs/media/swap_background.jpg" width="640" alt="outfit-rules 视频与海滨木栈道上的版本"></a></p>

> 本页译自 [README.md](README.md)；两者不一致时以英文版为准。仓库里的其他文档（评测、示例说明、方法和工具手册、更新记录）目前只有英文。`riffsheet.md` 是 agent 自己写的说明，不管你用什么语言提要求都用英文写；你用中文提要求时，agent 会用中文告诉你它看到了什么，你要的话它也会把这份说明译成中文。

## 安装

需要 ffmpeg 7 或更新版本，以及 Python 3.9 或更新版本。要识别说出的话，需要一个语音识别器：工具自带的是可选的 `faster-whisper` 包和它的语音模型。agent 判断一条视频说的话有用、而识别器还没装时，会告诉你装上能多得到什么、要花多少（下载量、磁盘空间、时间、联网），只有你同意才会安装（见[环境要求](#环境要求)）。

技能就是 `skills/riffsheet` 这个文件夹（`SKILL.md`、`scripts/`、`references/`、`schema/`）；下面除 Codex 插件以外的每种方式，都只把这个文件夹放进 agent 的技能文件夹，不带示例及其图片，也不带测试。

**1. 直接告诉你的 agent**（Claude Code、Codex，或任何能执行命令的 agent）：

```text
安装 https://github.com/riffkit/riffsheet 这个 riffsheet 技能，然后逐镜头拆解 ~/Downloads/clip.mp4
```

**2. 或者用 skills 命令行工具**（需要 Node）：`npx skills add riffkit/riffsheet`

**3. 或者作为插件安装。**在 Claude Code 里：`claude plugin marketplace add riffkit/riffsheet`，然后 `claude plugin install riffsheet@riffsheet`。在 Codex 里：`codex plugin marketplace add riffkit/riffsheet`，然后 `codex plugin add riffsheet@riffsheet`；Codex 会下载整个仓库（约 10 MB），从里面加载这个技能。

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

如果 riffsheet 对你有用，在 GitHub 上点个星，能让更多人找到它。

## 试一试

把一个视频文件交给你的 agent，用你自己的话提要求：

```text
逐镜头拆解这条视频：~/Downloads/ad.mp4
这条 TikTok 为什么能火？我想做一条自己的版本。
分析这条 Reel，把每条字幕和它出现的时间列出来。
```

几分钟后，你会得到供人阅读的 `riffsheet.md`，以及包含数据的 `riffsheet.json`；agent 还会用你的语言告诉你它看到了什么：每个镜头一行大白话、这条视频为什么能留住观众、你的版本必须保留什么。你说想做自己的版本时，它最后还会列出几种做法（自己拍、用代码或视频编辑软件、用我们做的 Riffkit），问你接着做哪一种。下面节选自示例里的一份 riffsheet，一条 8 秒、用西班牙语说话的视频：agent 自己写的说明，工具测得的表格放在其中（英文原文，以下原样引用，“…”处有省略）。看完整的 [`riffsheet.md`](examples/outfit-rules/riffsheet.md) 和它的 [`riffsheet.json`](examples/outfit-rules/riffsheet.json)。

> **8.042 s · 4 shots · one picture at a time · spoken on camera (es) · 4 spoken lines**
>
> | Shot | Time | How it comes in | Sound at the change |
> |---|---|---|---|
> | S2 | 2.375–4.125 s | cut; same framing, same size (the background in place) | none on it; nearest drop 2.24 s (-0.13 s) |
>
> S2 (2.375–4.125 s). A hard cut changes only her clothes: … The woman, in the same spot of the same white room by the glass door, now wears an oversized cream crewneck sweatshirt with one large photographic red apple printed across the front, and slim straight-leg medium-blue jeans: loose on top, fitted below. … Her brows are drawn together and her head tilts, a skeptical frown through the whole shot. From 3.750 s, as she says "no", the raised finger tilts side to side, a finger wag, until the cut. …
>
> | Caption | Words | On | Off | Times from |
> |---|---|---|---|---|
> | c2 | “holgado con ajustado” | 2.542 s | 4.125 s | measured (T4-T5) |
>
> - Every positive verdict gets the same drawn mark at the same place, appearing a quarter to half a second before the verdict is said; the negative gets a clearly negative face and gesture and no positive mark.

## 示例

两次用 0.4.0 跑的结果：全新的编程 agent 分析我们自己的视频。每个示例都附有 agent 写的说明和读数文件、它执行过的命令，以及它用到的其中四张图片。agent 写下的内容一字未改；按各自的命令重放，每份 riffsheet 都逐字节相同。每个示例的 README 写明先看什么，以及这次运行说明了什么。

| | |
|---|---|
| <a href="examples/red-carpet/"><img src="docs/media/hero_still.png" width="400" alt="red-carpet 示例中的一帧"></a> | <a href="examples/outfit-rules/"><img src="docs/media/example2_still.png" width="400" alt="outfit-rules 示例中的一帧"></a> |
| **[red-carpet](examples/red-carpet/)**：12 秒，按音乐剪辑，没有人对着镜头说话。语音识别自己选语言时，返回了一句韩语的套话；指定英语重跑，返回的是“Sorry, I cannot hear you. I'm kind of busy”。agent 在每个词上检查了她的嘴（闭着），把这些词作为配乐里的人声放到一边。工具找到 3 个镜头，由一处淡入和一处硬切相接；同一机位上的两处闪白不开始新镜头。两处镜头切换和两处闪白都落在响度峰值或上升处，而随机情况下约为 0.7 个。 | **[outfit-rules](examples/outfit-rules/)**：8 秒，对着镜头说西班牙语，带字幕。4 个镜头，4 句台词，每个“行”配一个对勾表情。3 个剪辑点中有 0 个落在响度峰值或上升处（随机约 1.1 个），5 次字幕出现中有 2 次落在上面（随机约 1.8 次）。台词的八个开始和结束时间里，有七个是在她的声音上测得的。她的声音下面是否一直有一个声音，工具判断不了，所以在第八个和一句台词中间的一个词尾，沿用语音识别的时间，标上 `~`，并列出在声音上测得的时间。 |

第三个示例 [in-this-town](examples/in-this-town/)（12 秒，有旁白，用 0.4.2 跑）附有一个用代码画出来的版本：[见下文](#从-riffsheet-到你自己的版本)。

## 你会得到什么

每条视频两个文件，用英文写成：

- `riffsheet.md`：agent 写给人读的视频说明，工具测得的表格放在其中：发生了什么；每个镜头，包括每一处镜头切换以及它怎么切进来；每句台词的时间、说话人、语速和停顿；每段字幕和每个图形元素出现与消失的时间，精确到毫秒；声音的测量值，以及 agent 由此推断出的声音是什么；这条视频为什么能留住观众、复刻时必须保留什么；agent 在画面帧上读出时间的地方，它和工具自己的测量相比如何。
- `riffsheet.json`：数据。这份说明；每句台词的时间、语速和词；每条字幕的分段、时间、位置、大小和颜色；每个图形元素的框和时间；声音的测量值；声音事件落在镜头切换、闪白和字幕出现处的情况；以及每个值的来源。格式见 [`schema/riffsheet.schema.json`](skills/riffsheet/schema/riffsheet.schema.json)。

如果你要整份说明的中文版（或其他语言），agent 会根据 `riffsheet.md` 另写 `riffsheet.zh.md`（或 `.es.md`、`.ja.md` 等）：所有时间和数字都不变，台词和画面上的字保留视频本身的语言。

## 它如何忠于画面

- **能测的就测。** 剪辑点时间、每条字幕出现的那一帧和消失的那一帧、镜头怎么运动，都从画面帧测得；响度、每个说出的词从哪里开始到哪里结束、每句话的语速，从声音测得。证据不足以确定一个测量值时，工具不给出这个值，并注明没有测得；词的开始或结束没能在人声上确定时，给出的时间标上 `~`：可能是语音识别给的时间，也可能是一段只因语音识别给这个词的时间范围才归到它名下的声音的时间。
- **agent 的读数与测量对照，但从不被推翻。** agent 在画面帧上读出时间的地方（逐词出现的字幕、淡出的箭头），工具拿它和自己对同一对象测得的边界比较，说明两者一致、差几帧，还是那里没有测量值。以 agent 的读数为准，`riffsheet.md` 会列出每一处差别。工具从不读 agent 写的文字。
- **声音是什么，靠推断，并且说明是推断。** 工具测量声音；agent 根据这些数字推断它是什么（只有人声、房间自身的底噪、音乐垫底、后加的音效），并注明是推断。
- **说清楚哪一步没有运行。** 如果没有装语音识别，或者语音识别出错，riffsheet 会在台词部分写明说出的话没有转写、原因是什么；它不会读起来像一条没人说话的视频。用别的识别器做的转写会注明。
- **除了 ffmpeg 不用装别的。** 纯 Python，只用标准库。不需要下载模型；语音识别是可选的。
- **解释视频为什么有效。** 每个节拍对观众起什么作用，复刻时必须保留什么，写成复刻可以逐条通过的检验。

agent 遵循的流程见 [`references/METHOD.md`](skills/riffsheet/references/METHOD.md)；每条命令的说明见 [`references/TOOL.md`](skills/riffsheet/references/TOOL.md)。

## 准确度

在 0.4.0 上测得，用十条短视频（8 到 45 秒；八条英语，一条中文，一条韩语）。每条视频由五个编程 agent 各拆解一次，用的都是 Claude 模型：用 0.4.0 的 Opus 和 Sonnet、不用任何工具的 Opus 和 Sonnet，以及用 0.3.2 版的 Opus。每份拆解都盲评、逐条对照这条视频的标准答案打分；五份用同一份答案，答案由逐帧和逐采样点的测量做成：一共 1,055 条事实，涉及剪辑点、画面上的文字、图形、台词、声音、画面内容和镜头运动。方法、全部表格和局限见 [EVAL.md](EVAL.md#measured-on-040)。

| 拆解者 | 正确 | 错误 | 错误在所作陈述中的占比 |
|---|---|---|---|
| Opus 用 0.4.0 | 856 | 16 | 1.7% |
| Opus 单独 | 791 | 25 | 2.8% |
| Opus 用 0.3.2 | 686 | 20 | 2.2% |
| Sonnet 用 0.4.0 | 553 | 51 | 6.2% |
| Sonnet 单独 | 247 | 123 | 18.5% |

在没有参与 0.4 开发的六条视频上（643 条事实）：Opus 用 0.4.0 正确 524、错误 12，Opus 单独 482 和 15，Opus 用 0.3.2 464 和 11，Sonnet 用 0.4.0 358 和 28，Sonnet 单独 165 和 67。在十条视频上，用 0.4.0 时，Opus 在每一类里说对的事实都不少于它单独时，剪辑点和台词两类一样多（64 和 67）；只看那六条留出的视频，它在声音一类少说对一条（79 比 80）。在十条视频中的一条上，它说对的事实比 Opus 单独时少。每个 agent 在每条视频上只有一次运行计分：用 0.4.0 的 Opus 和 Sonnet，计分的是最新的一次运行；在 0.4.0 对测量的最后一次改动会改变测量结果的两条视频上，用的是带这次改动的版本，在其余八条视频上，用的是这次改动之前的版本，那八条的测量结果两者一样（Sonnet 有一条视频用的是更早的一次运行）。这些运行之后，正式发布的版本只改了 `riffsheet.json` 里的两种标注；用它重新构建，每次计分运行的 `riffsheet.md` 都逐字节相同。同一个 agent 在同一条视频上跑两次，用同一份答案打分，曾相差 4 到 9 条正确陈述；台词上的持平和留出视频上的声音计数，都取决于在不同运行之间有变化的陈述，剪辑点上的持平来自给这些运行打分时对一条视频答案的一处更正，这处更正让 Opus 单独少了一条说对的剪辑点。打分者和做答案的也是 Claude 模型，可能和被评的 agent 有同样的盲点；事实不加权：一个颜色和一个剪辑时间各算一条。

0.4.1 的候选版本（也就是做最后几处改动之前的 0.4.1）在同样的十条视频和答案上逐条打了分：Opus 和 Sonnet 各用它把每条视频拆解一次，这些拆解和 0.4.0 测评里 Opus、Sonnet 单独以及用 0.4.0 的拆解在同一轮里一起盲评，后者重新打了分。重新打分后，那些拆解说对的事实比上表少、说错的比上表多（Opus 单独 759 和 31，Opus 用 0.4.0 825 和 20，Sonnet 单独 214 和 145，Sonnet 用 0.4.0 485 和 71），所以计数只能在同一轮打分之内比较。在这一轮里，Opus 用候选版本说对 822 条、说错 15 条（占所作陈述的 1.6%），单独时是 759 和 31（3.4%），用 0.4.0 是 825 和 20（2.1%）；Sonnet 用候选版本是 557 和 65（7.8%），用 0.4.0 是 485 和 71（8.7%），单独时是 214 和 145（21.3%）。在没有参与 0.4.0 开发的六条视频上：Opus 用候选版本说对 498 条、说错 10 条，Opus 单独 465 和 20，Opus 用 0.4.0 503 和 17；Sonnet 用候选版本 351 和 46，Sonnet 用 0.4.0 311 和 42，Sonnet 单独 148 和 77。Opus 用候选版本时，除了台词，每一类说对的事实都不少于它单独时；台词是 64 比 67。Opus 单独说对的台词事实里，有五条它说得不够准（四条只说对一部分，一条说得含糊），另有两条它说对了而 Opus 单独没有：那五条里，两条来自流程里关于听错的词的规则，以及 `--compare` 为一个更大的模型打印的识别分数，这两处都在这些运行之后改了；一条是打分上的问题；一条是 agent 自己对画面的判断；还有一条是 `TOOL.md` 的局限里已经写到的情形，0.4.1 没有改。这些运行之后做的改动没有打分。方法、全部表格和局限见 [EVAL.md](EVAL.md#measured-on-041)。

更早对工具本身的测量，包括剪辑点（在 0.1.0 上测得，六条视频的 25 个硬切中找到 24 个）和字幕时间（在 0.3.2 上测得，框贴近字幕时，245 次出现和消失里有 243 次相差不超过一帧），见 [EVAL.md](EVAL.md)；它们没有在 0.4.0 和 0.4.1 上重新测量。

## 它做不到什么

- **自己听。** 工具测量响度、词的时间、声音的各频段和停顿，以及声音事件落在镜头切换、闪白和字幕出现处的情况，但说不出那是什么声音。agent 根据测量推断，并注明是推断。模型能接收声音的 agent 可能会说它听到了什么，工具不检查这一点：它说听到了什么，只是它的说法，不是测量结果；这类说法有多准确，还没有打分。应我们邀请，有人用模型能接收声音的编程 agent，在 red-carpet 视频上跑过一次之前版本的听力流程（[#11](https://github.com/riffkit/riffsheet/issues/11)）：它对着闪光画面写下了相机快门声；只把声音给它的模型听时，它没有再提。另外，我们自己用两个更大的语音识别模型核对，不给任何提示，两个都一字不差地识别出了 agent 听到的较长那句唱词。没人说话时语音识别也可能返回文字：识别器自己估计可能不是说话的文字，工具会标出来，agent 检查嘴型后把它们放到一边（见 red-carpet 示例）。没被标出的文字也可能是音乐。没有语音识别时，就完全没有台词。
- **在音乐或房间噪声之上给每个词定时。** 工具在声音上测每个词从哪里开始到哪里结束。两个词之间没有安静的地方时，那里沿用语音识别给的时间，标上 `~`。人声下面一直有一个持续的声音时（至少一半的停顿里，它和说话声相差不到 20 dB，并且高于 -50 dBFS），不管是音乐还是房间本身的噪声，工具测出的每个边界，只有在边界两侧人声都比这个声音更突出时才保留：既要比边界外那段停顿里的声音突出，也要比这个声音在停顿里一直保持的音量突出（工具认为它在人声底下也是这个音量）。不突出的地方沿用语音识别给的时间，标上 `~`：比如一个鼓点贴着词，那里的音乐、呼吸声和人声差不多响，或者音乐在人声底下被压低、在人声刚结束时被剪断。如果某个停顿离这两条线之一很近，计数可能落在任意一边，摘要会说明工具判断不了这个声音是否一直都在，仍按它一直都在来对照每个边界，并列出因此沿用识别时间的每个边界在声音上测得的时间。词前后紧挨着人声、在语音识别给这个词的时间范围之内的呼吸声、鼓点或咔嗒声，仍会被当成这个词的开头或结尾；音乐正好在词的边界处涨起来，或者剪辑点上的音效，也是这样。识别器给一个词的几段声音之间隔着 0.2 s 或更长的安静时（比如旁白某个词之前那段安静里的一声敲击），落在远处那段声音上的边界保留那段声音的时间，标上 `~`，旁边列出这个词占有的每一段声音。台词的开始或结束要紧、又标着 `~` 的地方，流程让 agent 在画面帧上读出。red-carpet 里每个词的时间都是语音识别给的：这些词被判定不是说话、放到了一边，它们下面是音乐。outfit-rules 只有一个人声，下面是 agent 推断为很低的录音底噪；这个底噪是否在人声下面一直都在，工具判断不了：34 个词边界里有 16 个是在人声上测得的，在人声不比底噪突出的两个词尾沿用语音识别的时间，并列出在声音上测得的时间（4.01 和 7.32 s，识别给的是 3.96 和 7.22 s）。基准测试里用 0.4.0 的运行，按这种测量重新跑过：在一条人声下面垫着音乐的视频上，在这种测量之前做的运行有六句台词里的四句开始或结束差了 0.2 到 0.4 s；现在六句里有五句的开始和结束都在 0.2 s 以内，另一句的结束晚了 0.26 s，没有标记：最后一个词之后、跨过一个剪辑点的音乐被当成了人声。
- **自己读文字。** 工具找出字幕以及字幕何时变化；文字由 agent 从图片上读出。画面基本不动时，工具常常分不清字幕和它后面的画面：这时它会说明找常驻字幕的检测没有覆盖哪几秒、字幕样式为什么测不出来，agent 给出自己的判断并注明。
- **抓到每一处剪辑。** 同一机位内的跳切，要在一帧之内有十分之一以上的画面变化、其余画面不动、且颜色保持一致才会被找到：在一条 45 秒、固定机位的口播视频上，11 处跳切（其中一处不确定）找到 10 处（0.4.0 之前是 7 处）。更小的跳切会提示 agent 判断，或者找不到，藏在闪白下面的跳切也是这样；在同一背景上淡入另一套衣服、另一个人或另一个物体检测不到；缓慢的叠化可能漏掉。闪白只有在整个变化持续两到三帧时，才能和换画面区分开；更长的会算作镜头切换。全部已知局限见 [`references/TOOL.md`](skills/riffsheet/references/TOOL.md)。
- **处理好长视频。** 它为一分钟以内的片段设计，在 8 到 45 秒的片段上测试过。更长的视频照样能跑，但总览图的间隔会拉大；超过三分钟时，工具会提示哪些步骤会慢。
- **从链接下载视频。** 请给它视频文件。
- **检查 agent 写的内容。** 工具只拿 agent 读出的时间和自己的测量对照。`riffsheet.md` 里的说明是 agent 自己写的，不管你用什么语言提要求都是英文；它用你的语言给你的汇报，以及你要的译本，也是它自己写的；和 `riffsheet.md` 不一致时，以 `riffsheet.md` 为准。视频本身可以是任何语言：台词和画面上的字照原样保留。

## 时间和成本

大部分时间花在 agent 上。在十条基准测试视频上（8 到 45 秒），Opus 用 0.4.0 每条视频用时的中位数是 8.75 分钟（7 到 13.4），比不用工具的 Opus 稍长（中位数 8，5 到 11），比用 0.3.2 版少（中位数 13.25，9 到 15）；Sonnet 用 0.4.0 的中位数是 8.5 分钟（3 到 12）。这些是各次运行自己报的时间：Opus 大多用 shell 时钟计时，Sonnet 大多是估计。在 0.4.1 的测评里，Opus 用候选版本报的中位数是 11 分钟（8.5 到 17）；Sonnet 报的时间大多是估计，或者只计了运行的一部分。两个示例分别用了大约 10 和 6.5 分钟，执行了 29 和 24 条工具命令，打开了 25 和 18 张图片。agent 的用量主要来自它打开的图片和步骤数，所以流程会把命令和图片合并成尽量少的步骤；工具还会打印每张图片的尺寸和估计的 token 数；基准测试没有测 token 用量。

## 从 riffsheet 到你自己的版本

riffsheet 告诉你每个节拍起什么作用、你的版本必须保留什么。字幕、卡片、图形、节奏和剪辑，都可以根据测得的时间、框和颜色，用代码（ffmpeg、脚本）或视频编辑软件重建。如果画面的样子足够简单、画得出来，整个场景也可以：

<p align="center"><a href="examples/in-this-town/#from-the-sheet-to-your-own-version"><img src="docs/media/code_town.jpg" width="640" alt="上排是 in-this-town 视频每个镜头的一帧，下排是代码画出的版本里的同一帧"></a></p>

[in-this-town](examples/in-this-town/) 是我们自己的一条 12 秒视频。一个编程 agent 用 riffsheet 量过它、看过它的画面，再用大约 200 行 three.js 把四个镜头重新画了一遍，用了大约 24 分钟。3 个剪辑点和 4 条字幕全部与原片落在同一帧。画面更朴素，有些细节不一样；旁白用的是原片的声音，因为代码做不出人声。这只是对一条视频的一次尝试。[代码、时间对照和不一样的地方](examples/in-this-town/#from-the-sheet-to-your-own-version)（英文）。

实拍的人物、场景和产品没法这样画出来：它们需要摄像机，或者视频模型。

[Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=zh_readme_footage) 根据你的原视频生成这些画面，可以免费开始。你把视频文件或 TikTok 链接交给 Riffkit，它会自己分析视频，包括声音。Swap（替换）保留镜头，换掉镜头里的人或物；Adapt（改编）保留视频有效的地方，讲一个新故事。Riffkit 自己的技能会告诉 agent 如何配合 riffsheet 使用它。

前两个示例用 Swap 复刻后的样子：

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

MIT。见 [`LICENSE`](LICENSE)。
