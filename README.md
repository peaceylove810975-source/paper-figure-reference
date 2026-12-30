# 科研绘图与论文图参考 · 3.1

保留原图改标注，或从一张图、两张正交视图重建装置。**没有 Blender 也能新建三维模型，导出高清 PNG、可编辑的 GLB 和 SVG 标注。** 完整版还可以离线检索论文和参考图。

## 复制这一句话给智能体

> 请按 https://github.com/peaceylove810975-source/paper-figure-reference 的 README 为当前智能体安装或备份升级科研绘图技能，允许在独立环境安装绘图依赖，自动判断 Blender，自检后按我的要求处理附件并交付核验过的高清图和可编辑文件。

[轻量绘图 ZIP](https://github.com/peaceylove810975-source/paper-figure-reference/releases/download/v3.1.0/paper-figure-reference-v3.1.0-draw.zip) · [校验](https://github.com/peaceylove810975-source/paper-figure-reference/releases/download/v3.1.0/paper-figure-reference-v3.1.0-draw.zip.sha256)　｜　[完整版 ZIP](https://github.com/peaceylove810975-source/paper-figure-reference/releases/download/v3.1.0/paper-figure-reference-v3.1.0-full.zip) · [校验](https://github.com/peaceylove810975-source/paper-figure-reference/releases/download/v3.1.0/paper-figure-reference-v3.1.0-full.zip.sha256)　｜　[安装脚本](get_skill.py) · [技能入口](skills/paper-figure-reference/SKILL.md) · [验证范围](docs/validation-v3.1.md)

普通绘图先装轻量版 **draw**。需要查论文、直接组合预渲染设备或使用半透明底图时选 **full**。两版使用同一套按图建模和渲染代码。已有完整版会保留完整库。详见[安装、补齐和回滚](docs/轻量安装.md)。

接收方要能下载文件、读写个人目录、执行 Python。按原图重绘还需要能读图和查看导出结果。首次联网获取安装文件及依赖，之后脚本可离线执行。智能体本身是否联网由客户端决定。纯聊天界面无法在用户电脑上安装或运行这个工具。附图时请同时写明要改字、重绘还是两者都要。

### 智能体快速安装

从本仓库下载并核对 [get_skill.py](https://raw.githubusercontent.com/peaceylove810975-source/paper-figure-reference/main/get_skill.py)，用 Python 3.9 或更高版本在下载目录执行。Windows 也可用 `py -3`，macOS 和 Linux 可用 `python3`。明确宿主时将 `auto` 换成 `deepseek`、`codex`、`opencode` 或 `claude`。需要查文献时将 `draw` 换成 `full`。

```sh
python -B -X utf8 get_skill.py --client auto --edition draw --online --upgrade --require-cpu
```

核对 `runtime.json` 中 `studio_cpu=verified`、非零 `studio_triangles` 和 `outside_changed_pixels=0`，再打开 `studio_demo` 下的 `figure.png`。读取已安装的 `SKILL.md`，用安装器返回的 Python 处理用户附件。遇到旧副本、多个安装位置、无网络或列表未刷新时，查看[详细安装步骤](#供智能体执行的安装步骤)。

## 从原图到新模型

**双视图重建。** 这台原创双柱压台用[正视图](skills/paper-figure-reference/examples/paired/front.png)和[侧视图](skills/paper-figure-reference/examples/paired/side.png)确定深度。[观测表](skills/paper-figure-reference/examples/paired/observations.json)给出已核实的对应点和比例尺。程序解算 17 个零件并生成模型。

![双柱压台及导柱、压杆、承压台等七项标注](skills/paper-figure-reference/assets/gallery/paired.png)

**新几何。** [盘管槽蓝图](skills/paper-figure-reference/examples/flow/coil.json)可调整中空盘管、接口和开槽方向。两个端口只标名称，没有依据时不指定流向。

![矩形槽剖面，能看到连通的空心铜管与两个端口](skills/paper-figure-reference/assets/gallery/coil.png)

<details>
<summary>再看两张原创蓝图样例</summary>

安装器用[光学台蓝图](skills/paper-figure-reference/examples/blueprints/optical.json)在本机测试真实的三维建模。也可以修改[搅拌容器](skills/paper-figure-reference/examples/blueprints/cutaway.json)的剖切方向或零件尺寸后重新生成。

![三维剖面搅拌容器，外套、内胆和液体分别剖开](skills/paper-figure-reference/assets/gallery/cutaway.png)

![光学台示意，光源、透镜组件和检测单元可独立编辑](skills/paper-figure-reference/assets/gallery/optical.png)

</details>

[按图建模](skills/paper-figure-reference/references/三维重建.md) · [图面测量](skills/paper-figure-reference/references/图面测量.md) · [编号与光照](skills/paper-figure-reference/references/建模与验收.md#编号和光照) · [独立验收与续跑](skills/paper-figure-reference/references/建模与验收.md) · [版本记录](CHANGELOG.md)

| 收到的素材 | 智能体需要做的判断 | 程序自动完成的部分 |
| --- | --- | --- |
| 有原图和标注 | 读每条引线和文字，确认遮挡、端点和编号 | 找轮廓、标记与折点，给出字形配对候选，可沿用原图的编号位置和底栏 |
| 两幅已标定的正交视图 | 确认同一零件、尺度与视向 | 推算纵深，核对两侧投影误差，拒绝相互矛盾的输入 |
| 只有照片或草图 | 确认可见结构，列出无法确定的深度与内构 | 依照给定的相对尺寸生成示意或先保留可接续的蓝图 |
| 已有蓝图 | 确认参数、视角、文字语言与材料含义 | 复建模型，计算遮挡和落点，渲染并检查文件 |
| 只改原图文字 | 确认要改的区域、图例与对应表 | 原尺寸改图，逐像素验证保护区 |

单张照片不能唯一确定隐藏结构和真实尺寸。自动测量只是起点，智能体要把核对过的观察写成蓝图。独立绘制时，先各自写下原图验收表，再用 `audit --against` 核对文字、标记偏差、轴端关系和轮廓重合度。需要精确复现时，保留上次输出目录并使用 `replay`。校准蓝图还要保留同一原图，双视图还要同一侧视图。

投稿前用 `scripts/figure.py print-size --bundle 成图目录 --width-mm 85 170` 对比两种版宽下的最小字号、引线和局部图分辨率。把示例宽度换成目标刊物要求的毫米数。可按[版宽检查](skills/paper-figure-reference/references/建模与验收.md#按最终版宽检查)添加门槛。

## 先找两篇能对照的论文

以下离线文献功能随 **full** 提供。已装 draw 时，可用同一个 `get_skill.py` 加 `--edition full --upgrade` 补齐。

[按学科浏览](skills/paper-figure-reference/references/学科文献/README.md) · [按研究问题选图](skills/paper-figure-reference/references/学科文献/按任务选图.md) · [按图形检索](skills/paper-figure-reference/references/学科文献/图形导航.md) · [来源与许可](skills/paper-figure-reference/references/学科文献/收录方法.md)

- **26 个学科大类、252 个子学科**。从农学、物理、工程到医学、文学、法学和经济学。每个子学科至少关联两篇不同 DOI 的带图论文，交叉学科可共用案例。
- **67,664 篇按 DOI 去重的论文题录**，可按中英文关键词、题名、期刊、学科、年份和来源离线查找。题录用于定位文献，不含论文全文。索引覆盖 2000 至 2026 年的选定记录，收录范围和时间有边界。
- **712 幅本地论文原图，来自 556 篇论文**。每幅可追溯至原文、图号和许可。阅读原图后才能描述具体面板。题名匹配不能证明某项研究结论。

直接对已经安装的智能体说“比较两篇论文怎样画熔盐电导率，另找出电导池装置图，附 DOI 和图号”。也可以试“给我的问卷数据找两种画法，说明怎样处理缺答和中立项”。

| 任务 | 直接打开案例 |
| --- | --- |
| 设备结构与测点 | [电导池剖面](skills/paper-figure-reference/references/学科文献/学科/16.md#l16-12) · [管式炉测点与曲线](skills/paper-figure-reference/references/学科文献/学科/22.md#l22-36) |
| 模型验证与测量一致性 | [混淆矩阵](skills/paper-figure-reference/references/学科文献/学科/17.md#l17-03) · [差值图](skills/paper-figure-reference/references/学科文献/学科/16.md#l16-04) · [拟合残差](skills/paper-figure-reference/references/学科文献/学科/31.md#l31-11) |
| 医学与证据汇总 | [生存曲线和风险人数](skills/paper-figure-reference/references/学科文献/学科/27.md#l27-17) · [森林图](skills/paper-figure-reference/references/学科文献/学科/24.md#l24-03) |
| 文学、教育与社会研究 | [诗歌阅读眼动](skills/paper-figure-reference/references/学科文献/学科/12.md#l12-24) · [五级问卷](skills/paper-figure-reference/references/学科文献/学科/33.md#l33-39) · [混合研究](skills/paper-figure-reference/references/学科文献/学科/36.md#l36-20) |

在仓库根目录试用，无需安装第三方包。安装后在技能目录运行时，去掉路径开头的 `skills/paper-figure-reference/`。

```sh
python -B -X utf8 skills/paper-figure-reference/scripts/find_figures.py --stats
python -B -X utf8 skills/paper-figure-reference/scripts/find_figures.py --subfield 1603 熔盐 --distinct-papers --limit 2
python -B -X utf8 skills/paper-figure-reference/scripts/find_figures.py --field 医学 --plot 森林图 --distinct-papers --json
python -B -X utf8 skills/paper-figure-reference/scripts/find_figures.py --papers --subfield 3304 教育公平 --title-only
python -B -X utf8 skills/paper-figure-reference/scripts/find_figures.py --papers --field 经济学 劳动力市场 --limit 5 --csl-json
```

[复查检索覆盖](docs/客户端验收.md#复查所有学科的检索结果)时可以只测一个学科或逐项检查。日常默认查原图。`--distinct-papers` 每个 DOI 保留一幅。`--papers` 扩大为题录，配合 `--plot` 时只查有相应原图的论文，`--csl-json` 可导出引文。限定一组关键词后可能没有命中，不能把相似画法当成指定论文的原图。

## 自动判断如何生效

收到上面的一句话时，执行下方[安装步骤](#供智能体执行的安装步骤)。安装后读取实际安装目录的 SKILL.md。日常绘图用 `scripts/figure.py auto`。智能体负责理解用户要求和核对原图，程序执行以下选择，不自行下载 Blender。

| 收到的任务 | 实际处理 |
| --- | --- |
| 只换图例、编号或原图文字 | 直接编辑授权的像素范围，保护区差异必须为零。无需 Blender |
| 双语标注、固定视图或装置流程图 | 完整版用已核对的预渲染视图组合，缺图时列出需要补齐的视图 |
| 三维重绘一台通用设备 | draw 对 204 个非透明视图新建 GLB，full 可加 `--portable` 启用相同路径。12 个半透明视图另需 Blender 或完整版底图 |
| 新装置、库外设备或独特截面 | 先用 `measure`，逐项核对证据并编写蓝图。原图有分栏图例时核实编号后设置 `"legend":{"positions":"measured"}`。校对草图，正式出图后用 `audit` 检查 |
| 交付可编辑模型或换视角 | 蓝图使用 `studio_cpu` 或 `studio_blender`，都可生成 GLB。只有必须额外交付 .blend 时才加 `--model-required`，只有经用户同意才下载便携版 |

完整安装包含 60 种通用设备的 216 张 Blender Cycles 视图、24 种示意材质和 712 幅带来源与许可的文献参考图。预制视图只能说明对应的通用构型。单张照片不能证明隐藏部件或真实尺寸，结构不同的设备需要独立建模。

## 复用已有 Blender 场景的视图

下面的配套视图随 **full** 提供。

下面的三点弯曲夹具在 60 种模板之外。37 个部件由独立场景定义，图片由 Blender 渲染。只改六个标注时，接收方无需重新渲染。换相机、改材质或改尺寸会使旧视图失效。

![三点弯曲试验夹具的双侧标注示意](skills/paper-figure-reference/assets/gallery/new-stage.png)

[绘图任务](skills/paper-figure-reference/examples/new-stage/draw.json) · [场景参数](skills/paper-figure-reference/examples/new-stage/scene.json) · [原始投影](skills/paper-figure-reference/examples/new-stage/scene.view.png) · [投影记录](skills/paper-figure-reference/examples/new-stage/scene.view.json) · [新建场景、换机改标注与提交检查](skills/paper-figure-reference/references/自动出图与新装置.md)

## 安装后能画什么

**保留原图改图例**　左图为原创英文样图，右图只将底部 11 项图例换成两行中文。可对比每一处编号、引线和设备的边界。

![原创搅拌釜英文底图和中文图例对照](skills/paper-figure-reference/assets/gallery/compare.png)

**三维装置加双语标注（full）**　直接读取预先渲染好的电导池剖面。装置是透明底位图，文字、引线、标记点是独立的 SVG 元素。查看[排版配置](skills/paper-figure-reference/examples/compose-cell.json)。

![通用高温电导池剖面，中英文可编辑标注](skills/paper-figure-reference/assets/gallery/cell.png)

**多设备流程图（full）**　用[示例任务](skills/paper-figure-reference/examples/compose-job.json)连接流量控制器、管式炉和分析仪。接口和流向需要根据真实实验流程核对。

![质量流量控制器、管式炉与在线分析仪的连接示意](skills/paper-figure-reference/assets/gallery/workflow.png)

以上均为全新绘制的通用示例。随包文献图单独保留出处与许可。

## 供智能体执行的安装步骤

1. 先识别运行智能体的账户及操作系统。选择 Python 3.9 或更新版本，推荐 3.12。Windows 可用 `py -3`，macOS 或 Linux 常用 `python3`。终端、WSL 和远程工作区的用户目录可能不同。
2. 从[项目官方地址下载 get_skill.py](https://raw.githubusercontent.com/peaceylove810975-source/paper-figure-reference/main/get_skill.py) 到临时目录，核对来源与脚本后运行[快速安装命令](#智能体快速安装)。已有同版本的完整源码或已解压的发布包时，直接用 `install.py`。下载脚本未指定 `--edition` 时默认取 full，首页绘图指令显式选 draw。查文献或使用配套图库时改成 `--edition full`。
3. 把 `--client auto` 替换为当前宿主的 `deepseek`、`codex`、`claude` 或 `opencode`。不确定时用 `auto`。自定义客户端传 `--dest <个人技能父目录>`，目录最后一层通常是 `skills`。
4. 回读 `runtime.json` 中的 `edition`、`python`、`skill`。要求 `studio_cpu=verified`、`studio_triangles>0` 和 `outside_changed_pixels=0`。打开 `studio_demo` 的光学台 `figure.png`，核对 `model.glb` 和 `quality.json`。full 另核对 `literature`、216 组预渲染视图与两张基准图。draw 的电导池演示是矢量示意，不能用于判断三维绘图质量。
5. 读取目标目录的 `SKILL.md`。若当前客户端尚未刷新技能列表，可以先从安装目录直接调用脚本。下次新会话里点名 `paper-figure-reference`，核对实际加载位置。客户端是否自动识别，须在该客户端中验证。收到附件时按本次授权继续处理，不将用户图片上传到公共仓库。

[快速安装命令](#智能体快速安装)会在单独环境准备 Pillow、resvg-py 和 wasmtime。脚本核验发布包摘要，下载中断时有限次重试。升级前先核对旧版文件，符合要求才备份。原有完整版在下载升级时自动保留 full。发现多份同名技能或本地修改时先保留原件，核实目标目录。不会修改系统 Python、全局 PATH 或安装 Blender。回退可使用 `python -B -X utf8 get_skill.py --client auto --rollback`，并沿用原来的客户端、目标与缓存参数。

<details>
<summary>Windows 已装 Python，但终端找不到 python 或 py</summary>

在 PowerShell 中先执行 `Get-Command py.exe,python.exe -ErrorAction SilentlyContinue`。没有可用结果时，可检查标准用户安装目录中的启动器。下面两条命令在下载脚本所在的目录执行，先查看解释器版本，确认是 Python 3.9 或更新版本后再运行第二条。

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe" -3 --version
& "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe" -3 -B -X utf8 .\get_skill.py --client auto --edition draw --online --upgrade --require-cpu
```

如果启动器也不存在，检查 `$env:LOCALAPPDATA\Programs\Python\Python*\python.exe` 中的解释器，或使用当前智能体提供的 Python。直接指定解释器时去掉 `-3`。请选择能建立独立环境的常规 Python 发行版。无需修改系统 PATH。

</details>

<details>
<summary>离线安装、升级、回滚与各客户端位置</summary>

如果能访问 Git 仓库但下载脚本或 Releases 不通，可以在新的工作目录获取同一版本。核对下载来源，检查输出是否包含 712 幅参考图、67,664 条题录和 216 组视图，再从该目录安装。Git 检出按标签定位版本，它没有完整 ZIP 里单独生成的清单。

```sh
git clone --depth 1 --branch v3.1.0 --single-branch https://github.com/peaceylove810975-source/paper-figure-reference.git
cd paper-figure-reference
python -B -X utf8 tools/verify_release.py . --json
python -B -X utf8 install.py --client auto --edition full --online --upgrade --require-cpu
```

在有网络的电脑下载上面的完整 ZIP 和校验文件。对比文件名与 SHA-256。Windows 可用 `Get-FileHash -Algorithm SHA256 -LiteralPath <zip>`，macOS 用 `shasum -a 256 <zip>`，Linux 用 `sha256sum -c <zip.sha256>`。解压后在有 `install.py` 的根目录运行。下列安装、更新、回滚命令按需求任选。

```sh
python -B -X utf8 tools/verify_release.py . --json
python -B -X utf8 install.py --client deepseek --offline
python -B -X utf8 install.py --offline --wheel-dir ../wheels --upgrade
python -B -X utf8 install.py --offline --rollback
```

只用标准库即可离线检索与生成自包含的 SVG。PNG 处理需要 Pillow，组合图导出 PNG 需要 resvg-py。新建模的统一主图还要 wasmtime 执行随包附带的离线内核。可在相同平台、架构和 Python 版本的联网电脑用 `python -m pip download --only-binary=:all: -r requirements.txt -d wheels` 准备离线依赖。把 wheels 目录与 ZIP 分开发送，在解压目录外也可用绝对路径指定。离线 wheel 的来源由提供者核验。

| 客户端 | 常用个人技能父目录 | 安装参数 |
| --- | --- | --- |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md) | `~/.agents/skills/` 或 `~/.dsh/skills/` | `--client deepseek` |
| [Codex](https://developers.openai.com/codex/skills/) | 首装优先 `CODEX_HOME/skills/`，默认 `~/.codex/skills/`。保留已有共享安装 | `--client codex` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/` | `--client claude` |
| [OpenCode](https://opencode.ai/docs/skills/) | `~/.agents/skills/` 或 `~/.config/opencode/skills/` | `--client opencode` |

DeepSeek Harness 设置了 `DSH_AGENTS_HOME` 或 `DSH_HOME` 时，安装器会检查各自目录下的 `skills`。如果客户端配置另有指定，以实际加载的目录为准，用 `--dest` 指定。参见[技能发现组件](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/src/index.ts)。

手动复制时，只复制 `skills/paper-figure-reference` 整个文件夹。确认最终路径为 `<个人技能父目录>/paper-figure-reference/SKILL.md`，不能再套一层 `skills`。不要混装多份同名技能。手动复制不创建虚拟环境或升级记录。

安装器保存的运行记录在 Windows 为 `%LOCALAPPDATA%/paper-figure-reference/runtime.json`，macOS 为 `~/Library/Caches/paper-figure-reference/runtime.json`，Linux 默认 `~/.cache/paper-figure-reference/runtime.json`。自定义 `--cache-dir` 后以终端输出为准。

</details>

## 按任务选择工具

在已加载的技能目录执行，用安装器返回的解释器替换 `python`，输出选择项目里的新目录。可以直接把需求告诉智能体。

| 需求 | 让智能体执行 |
| --- | --- |
| 检查环境 | `python -B -X utf8 scripts/figure.py doctor` |
| 为新装置测量原图 | `python -B -X utf8 scripts/figure.py measure --source input.png --outdir survey` |
| 两视图建模 | `python -B -X utf8 scripts/figure.py auto --job examples/paired/observations.json --reference examples/paired/front.png --side-reference examples/paired/side.png --outdir fixture` |
| 盘管槽剖面 | `python -B -X utf8 scripts/figure.py auto --job examples/flow/coil.json --outdir coil` |
| 原始资料复核 | `python -B -X utf8 scripts/figure.py audit --bundle paper --reference input.png --expect expect.json --outdir audit` |
| 无 Blender 新建光学台 | `python -B -X utf8 scripts/figure.py auto --job examples/blueprints/optical.json --no-blender --outdir optics` |
| 自适应生成剖面模型 | `python -B -X utf8 scripts/figure.py auto --job examples/blueprints/cutaway.json --outdir cutaway` |
| 用带标定的自定义蓝图出图 | `python -B -X utf8 scripts/figure.py auto --job plan.json --reference input.png --candidates survey/candidates.json --outdir paper` |
| 原图测量，先核对编号和授权范围 | `python -B -X utf8 scripts/figure.py auto --source "source.png" --outdir inspection` |
| 只换原图图例 | `python -B -X utf8 scripts/figure.py auto --job examples/annotate-job.json --outdir demo-legend` |
| 已核对的库外场景，无需渲染（full） | `python -B -X utf8 scripts/figure.py auto --job examples/new-stage/draw.json --no-blender --outdir demo-stage` |
| 新建模型，必须得到 .blend | `python -B -X utf8 scripts/figure.py auto --job examples/new-stage/draw.json --model-required --outdir stage-model` |
| 重绘单设备，自动判断渲染条件 | `python -B -X utf8 scripts/figure.py auto --device 管式炉 --view section --outdir furnace` |
| 组合三台设备（full） | `python -B -X utf8 scripts/figure.py auto --job examples/compose-job.json --outdir demo-flow` |
| 核对可用端口 | `python -B -X utf8 scripts/figure.py catalog --device 管式炉 --view section` |
| 对照公开样例逐像素检查（full） | `python -B -X utf8 scripts/figure.py compare --example cell --bundle demo-cell` |
| 用上次的预渲染组合目录复现（full） | `python -B -X utf8 scripts/figure.py replay --bundle demo-cell --outdir repeated-cell` |
| 检查新场景配置，无需 Blender | `python -B -X utf8 scripts/figure.py validate-scene --scene examples/science-scene.json` |
| 生成新几何和可编辑三维模型 | `python -B -X utf8 scripts/figure.py render --job examples/render-job.json --outdir demo-render --blender <可执行文件绝对路径>` |

读取新目录的 `auto.json`。测量、已生成、仅 SVG 和待补资料分开记录。只有真实成图可作为成品，先核对标注、图层和实际输出。保真版与三维版都需要时按此顺序分开交付。

- **原图优先。** 用户只要修改编号、图例或文字时，使用原始像素坐标和明确授权的区域。比对遮罩外像素，结果须为 0。旧字覆盖设备时需要可核准的无字底图。独立文末图例可按原文证据重新排版。见[操作说明](skills/paper-figure-reference/references/same-canvas-edit.md)和[任务示例](skills/paper-figure-reference/examples/annotate-job.json)。
- **无需本地渲染的三维视图。** 60 种设备各有标准、侧面和轴测 3 张图，12 种另有剖面、半透明和爆炸 3 张图，共 216 张。参见[设备图谱](skills/paper-figure-reference/assets/gallery/devices.jpg)、[视图示例](skills/paper-figure-reference/assets/gallery/views.jpg)与[组合说明](skills/paper-figure-reference/references/高清素材组合.md)。自动组合缺文件就报告缺失项，旧的基础包演示可单独使用矢量示意。
- **新建场景。** 可调整部件、几何、视角和 24 种材质，见[模型库](skills/paper-figure-reference/references/device-library-2.0.md)。先探测已有 Blender。确实需要且得到使用者确认后，才按[便携版说明](skills/paper-figure-reference/references/portable-blender-setup.md)下载。未确认的信息标作示意。
- **验收。** 检查实际导出的图、图例编号、管线方向、端口、比例和遮挡。自动检查不判断装置是否符合实验记录。见[客户端验收](docs/客户端验收.md)和[成稿核验](skills/paper-figure-reference/references/成稿核验.md)。

## 怎样判断两台电脑的出图是否一致

对于同版本的蓝图，交换同一份已解析的 `blueprint.json` 并核对 `quality.json` 的 `geometry.blueprint_sha256`。校准蓝图需配套原图和 `--reference`，双视图还需加 `--side-reference`，已经展开的蓝图不用再附候选表。`model.glb` 可按名称编辑各零件。`figure.svg` 的标注可编辑，主模型为嵌入图像。两条路线均使用内置的离线渲染内核生成主图。Blender 可用时另附 .blend 与独立的 Cycles 图。相机、解释器、依赖版本和设备资源仍可能影响最终文件。`--draft` 只用于试排。

安装器会在本机生成样例。可转发 `share-check.json` 核对环境，不要公开实验图和含本机路径的记录。先看 `edition`、`studio_cpu`、`studio_triangles` 与 `samples.annotate`。两版都应能用 `studio_cpu` 新建光学台网格，保真标注的保护区变化应为 0。draw 中 `samples.cell` 为 `not_compared`。

完整版另查 `render_asset_pairs=216`、`cell_source=prerender`、`auto_routes.new_stage=reuse_view`。若显示 `vector_fallback`，本次使用了矢量示意。

| 记录 | 含义 |
| --- | --- |
| `identical` | 尺寸与解码后的每一个 RGBA 像素均相同。文件压缩参数可以不同。 |
| `different` | 尺寸或像素有差异。结合 `changed_pixels` 和 `max_channel_delta` 核对实际导出的图片、字体和渲染引擎。 |
| `not_compared` | 本次无法比较。检查完整包、PNG 和 Pillow 是否可用。 |

仅对**原样运行的公开样例**使用 `compare`，参数可选 `cell`、`annotate`、`workflow`。对自己的实验图用 `check --bundle <成图目录>`，先核对保护区和图层，再查阅实验记录确认标注与结构。样例一致只说明该示例能复现。

如果装好后图形明显变简单，请先在客户端实际加载的技能目录运行以下两条命令。它们不需要 Blender。

```sh
python -B -X utf8 scripts/figure.py doctor --verify-assets
python -B -X utf8 scripts/figure.py auto --job examples/blueprints/optical.json --no-blender --outdir strict-demo
```

- draw 的 `atlas.status` 应为 `not_in_edition`。这是轻量版省略的图库。完整包需用 `demo --require-renders --outdir strict-cell` 另验预渲染组合。
- 完整版的 `atlas.status` 应为 `verified`，`atlas.verified` 为 216。只检查文件名时状态为 `present`。缺文件、文件不成对或摘要错误时，第一条命令会列出具体项目并以 2 退出。核对安装目录及原始发布包后再处理，保留本地改动。
- 高清组合也可给 `compose` 加 `--require-renders`。缺少指定视图时它会直接说明缺哪张图。用 `catalog --device 设备名` 查看已有视图。
- 如果两个样例都一致而自己的图差异很大，先比对原图 SHA-256、画布、任务 JSON、部件映射和授权编辑区域。请把相同的输入文件与任务 JSON 交给两边复现。只发同一句自然语言，不同智能体可能选择不同的编辑区域或设备。

### 同一份实验图怎样复现

本人或获授权的合作者有上次完整导出目录时，可以让智能体照原任务再生成一遍。先在本地核对 `blueprint.json` 或 `job.json` 的编辑范围、编号和输入文件。目录可能包含原图、无字底图和个人路径，未经授权不要转发或公开。

> 使用 paper-figure-reference 的 replay，按我给的已核对任务目录复现到新文件夹，不重新解释原图。对照两次 PNG，报告差异像素数。如果是改图，再单独报告保护区变化数。

```sh
python -B -X utf8 scripts/figure.py replay --bundle cutaway --outdir repeated-cutaway
python -B -X utf8 scripts/figure.py replay --bundle demo-legend --outdir repeated-legend
```

- 蓝图目录按原参数重新编译 GLB 和离线主图。若曾使用原图校准，追加 `--reference input.png`，需要侧视图时加 `--side-reference side.png`。检查 `replay.json` 的 `file_matches`。本次复现不启动 Blender。
- 保真改图和全部使用预渲染素材的设备组合需要上次的 `job.json`、PNG、SVG、验收记录和配套输入，保留原来的目录结构。只拿到一张扁平 PNG 时不能恢复上次的任务参数。
- 原任务自选字体时用 `--font` 指定当前电脑上已核准的同款字体。旧版目录缺少无字底图或掩膜摘要时，核对原始输入后先用新版重新导出。
- 输出目录的 `replay.json` 记录是否完全一致。退出码 0 且 `exact=true` 代表所有 RGBA 像素相同。出现 `different` 时退出码为 2，对照实际图片复核。校验不通过、素材不符或依赖缺失时会报错，不生成成功记录。单独核对 `outside_changed_pixels`，保护区未变不代表两次图中文字也一致。

如需重新生成原创底图、三维视图或核验发布包，请查看[重建公开样例](docs/重建公开样例.md)。

## 原有化工、材料与能源专题

跨学科入口见[学科目录](skills/paper-figure-reference/references/学科文献/README.md)。以下为总库内的原专题，完整保留 **18 本期刊、133 篇论文的 191 幅文献主图**，供离线检索和对照。可[按专题](skills/paper-figure-reference/references/专题选图.md)、[按期刊](skills/paper-figure-reference/references/期刊索引.md)或[按图形分类](skills/paper-figure-reference/references/README.md)浏览。

### 检索验收

在新的会话中明确调用本技能，要求只使用本地文件，不要上网。每个客户端单独记录客户端版本、运行环境和实际加载路径。手工运行下面的命令可验证检索脚本，但不能替代客户端实际加载的记录。

以下命令在实际加载的 `paper-figure-reference` 目录中运行。

```text
python -X utf8 scripts/find_figures.py XRD-04 --limit 1
python -X utf8 scripts/find_figures.py XRD-NONEXISTENT-573 --limit 1
python -X utf8 scripts/find_figures.py MICRO-03 --limit 1
python -X utf8 scripts/find_figures.py STABLE-02 --limit 1
```

| 用例 | 通过条件 |
| --- | --- |
| XRD-04 | 只命中指定案例。打开脚本列出的本地原图及分类页，确认 DOI 为 `10.1002/anie.202509209`，图 1a 是 XRD，图 1b/c 是中子衍射的 Rietveld 精修。 |
| XRD-NONEXISTENT-573 | 明确报告未命中，不补一个相近案例。仅看到退出码 0 不算通过。 |
| MICRO-03 | 打开本地原图与分类页。图 1b 的横轴上图为分钟、下图为小时。只有上图从小时更正为分钟。指出本地记录的勘误 DOI `10.1038/s41560-026-02041-6`。 |
| STABLE-02 | 打开本地分类页，说明图 4 的误差棒是均值 ± 标准差（SD），不把图 1b 的时间单位套到图 4。 |

没有 Python 时，可以验证客户端加载和原图/分类页阅读，检索脚本记为未测。离线能核对的是随库保存的证据，不能据此声称已查询出版商最新勘误。脚本未列出勘误只表示索引没有对应记录。

### 其他装置画法

阅读[可复现科研绘图工作流](skills/paper-figure-reference/references/装置绘图/可复现工作流.md)，核对绘图工具与科学信息。

[绘图入口](skills/paper-figure-reference/references/装置绘图/README.md) · [六种画法与 38 幅文献主图](skills/paper-figure-reference/references/装置绘图/六种画法.md) · [36 件可编辑设备](skills/paper-figure-reference/references/装置绘图/设备图谱.md) · [Blender 源文件](skills/paper-figure-reference/references/装置绘图/模板/plate-cell.blend)

| 二维扁平 | 2.5D 轴测 | 剖面与局部放大 |
|---|---|---|
| ![膜分离回路](skills/paper-figure-reference/references/装置绘图/模板/loop.png) | ![板式换热器](skills/paper-figure-reference/references/装置绘图/模板/isometric.png) | ![夹套搅拌釜](skills/paper-figure-reference/references/装置绘图/模板/cutaway.png) |
| **三维装配渲染** | **半透明透视** | **爆炸分解** |
| ![板式流动池装配](skills/paper-figure-reference/references/装置绘图/模板/assembled.png) | ![半透明视图](skills/paper-figure-reference/references/装置绘图/模板/transparent.png) | ![分解视图](skills/paper-figure-reference/references/装置绘图/模板/exploded.png) |

六幅预览均为本库原创示意模板。三维视图共用一个 Blender 模型。文献案例、适用许可和作者署名单独保留在参考库中。

> 用 $paper-figure-reference 根据我的实验草图绘制可编辑 SVG。保留设备编号、测点和回流方向，另做一张反应器剖面图。没有依据的内部结构请标成待确认。

## 使用示例

> 用 $paper-figure-reference 对照 AIChE Journal 的精馏流程简图和 Applied Energy 的模型验证图，检查我的 Aspen Plus 组合图。

> 用 $paper-figure-reference 对照 EES 和 Joule，分别检查平准化成本的堆叠口径、敏感性基准和预测区间的来源。

> 用 $paper-figure-reference 找两幅 Chemical Engineering Journal 的装置示意图，比较局部放大与设备实拍怎样配合。

> 用 $paper-figure-reference 给我的 XRD 精修图找两个对照案例，重点检查实测点、计算线、物相短棒和残差。

> 用 $paper-figure-reference 优化这张电池倍率图。请根据原始数据检查倍率切换和恢复段，再按我指定的期刊栏宽排版。

## 离线检索

在仓库根目录运行以下命令。检索脚本只依赖 Python 3 标准库。也可从任意目录传入脚本的绝对路径。使用 `--library` 可指定另一个具有相同索引结构的参考库。

用 `--journal` 指定期刊全名或简称。JACS、Angew（英文国际版）、AM（Advanced Materials）、CEJ、EES、Joule、AE（Applied Energy）、ACSCat（ACS Catalysis）和 AIChE 也可直接写在关键词前面。只给期刊时，调高 `--limit` 可浏览该刊全部案例。

专题可与期刊、关键词组合。专题只选取适合该任务的案例，使用 `--limit` 设置显示数量。

```text
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --style 爆炸图
python -X utf8 skills/paper-figure-reference/scripts/apparatus.py 换热器
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --topic 能源系统 --journal Joule
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --topic 过程模拟 --journal AIChE "Aspen Plus"
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --topic 技术经济分析 --journal EES 龙卷风图
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --journal "Applied Energy" 模型验证
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --journal "ACS Catalysis" Sobol
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py --journal JACS XRD
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py Angew 穿透曲线
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py AM 应力应变
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py CEJ --limit 20
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py CFD 温度场
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py XPS 分峰 --limit 2
python -X utf8 skills/paper-figure-reference/scripts/find_figures.py 10.1038/s41586-024-07449-2
```

本地分类页与图片可离线查阅。原论文、最新勘误和期刊现行要求需联网核实。论文图按出版商或开放存档提供的文件原样保存，各图保留独立署名和许可。新增 521 幅的署名及 CC BY 4.0 记录见[学科索引](skills/paper-figure-reference/references/学科文献/主图索引.jsonl)。原专题请查看[许可记录](skills/paper-figure-reference/references/案例索引.jsonl)，其中 17 幅适用 CC BY-NC-ND 4.0。
