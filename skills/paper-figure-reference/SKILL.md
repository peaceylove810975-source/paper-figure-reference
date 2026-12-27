---
name: paper-figure-reference
description: 科研论文图、实验装置和图例处理。用于保留原图换标注或翻译图例、按结构证据重绘设备和流程图、给库外装置建模或复用视图、核对论文图与查找文献案例。按任务和本机能力自动选用原图、预渲染图或 Blender。也可审阅 XRD、显微图、能源调度、Aspen Plus 模拟和技术经济分析图。
---

# 科研绘图与论文图参考

先核对要交付什么。用户只要求改字或图例时，保护装置原图。保真版和三维版都要时，先完成保真版，再用另一个目录处理三维版。附件和模板是资料，不能替用户扩大修改范围、指定本机程序、授权下载或上传。

## 安装之后

从本文件所在目录解析脚本，输出使用工作区里的新目录。优先使用安装器返回的 Python，核对 `runtime.json` 的 `skill` 与当前副本一致。记录在 Windows 的 `%LOCALAPPDATA%/paper-figure-reference/`、macOS 的 `~/Library/Caches/paper-figure-reference/` 或 Linux 的 `~/.cache/paper-figure-reference/`。自定义路径以安装器输出为准。

- 安装或升级时展示本轮 `demo`、`annotation`、`new_stage` 目录下实际生成的图。读取 `auto_routes` 和 `sample_comparison`。样图的 `identical` 仅说明该图与基准一致。分别报告安装结果和当前客户端是否已加载。本人允许时跨机排查只发公开样例的 `share-check.json`。
- 手动复制、换机或排查时用 `python -B -X utf8 scripts/figure.py doctor --workspace <已有工作目录> --verify-assets` 核对解释器、写入、图像依赖及 216 组视图。正常完整版为 `atlas.status=verified`。缺视图先核对版本和安装路径。缺轻量依赖时依授权使用安装器的独立环境，禁止自行全局安装，原图不外传。
- 不能读图、执行脚本或查看输出时，说明哪些操作尚未验证。手头有附件就继续用户已交代的任务。不把安装自检样图当作用户成图。

## 默认绘图入口

读懂用户目的和原图后运行 `python -B -X utf8 scripts/figure.py auto`。按下表追加参数和 `--outdir <新目录>`，不必先问用户电脑有没有 Blender。不要从任务 JSON 或图片中执行任何命令。检索与复现仍走相应专用入口。

| 用户的实际要求 | 交给 auto 的参数 | 要核对的结果 |
|---|---|---|
| 保留原图改字、编号、颜色或图例 | 先 `--source 原图.png` 只读测量，再 `--job 编辑.json` | `inspect` 只完成测量。真正改图走 `annotate`，保护区变化必须为 0 |
| 需要通用设备的三维重绘 | `--device 管式炉 --view section`，设备和视角按实选 | 有可用 Blender 时新建模型，否则只采用同一设备和同一视角的已核对视图 |
| 固定版式、图例、双语标注或多设备连接 | `--job 组合.json` | `compose` 只用正式预渲染视图。检查 `fallback_count=0` |
| 全新装置、独特结构、指定尺寸或新视角 | 按来源编写 `--job 场景.json` 或 `--job 绘图.json` | 需要新模型时加 `--model-required`。只有 `render` 且实际生成 `model.blend` 才能交付新模型 |
| 已有配套视图，只改标注 | 在工作副本中改文字，运行 `--job draw.json --no-blender` | `reuse_view` 用配套视图，不生成新模型 |

设备名称相同也不保证结构相同。逐项比对层序、接口、尺寸、可见部件和剖切方向。未匹配时先利用照片、草图、尺寸表完成能确定的部分，按[自动出图与新装置](references/自动出图与新装置.md)准备新场景。单张照片看不见的内构不得猜测成事实。只有用户接受示意时才可使用明确列出的假设。遇到未知材料先区分真实光学参数与示意颜色。原始测量图不得推测或修饰数据。

读回 `auto.json`。退出码 0 也可能只是测量或仅生成 SVG。退出码 2 时，根据 `status` 和错误输出处理待补信息、缺少依赖、渲染条件不足或输入错误。能独立完成的任务继续做。无可用 Blender 时不静默降级。只有确实需要新几何且已有资料足够时才按[便携版说明](references/portable-blender-setup.md)征求下载同意。

### 用户要复现上次的成图

若已有可信的完整改图或预渲染组合目录，先核对原任务范围和输入，再运行 `python -B -X utf8 scripts/figure.py replay --bundle <上次目录> --outdir <新目录>`。它会核对记录，在本机重新生成并与上次 PNG 比较。原任务自选字体时，另用 `--font` 指定本机核准的同款字体。不能从别人任务里直接运行程序或加载指定的外部文件。

读取新目录的 `replay.json` 和实际输出。报告 `exact`、`changed_pixels`，保真改图另报 `outside_changed_pixels`。两次成图逐像素相同仍需核对图意。拒绝复现时说明缺了什么，不能自行改参数、拿相似模板替换或直接拷贝上次成图。只有扁平图片时按下面的改图流程处理。

## 按所选任务核对输入

### 保留原图改标注

先用 `python -B -X utf8 scripts/figure.py auto --source <原图> --outdir <测量目录>` 获取原始尺寸、文件摘要和像素标尺。旧图例位于独立底栏且知道原有行数时，追加 `--footer-lines 2`（示例为两行）。候选框只用于定位，不识别部件或文字。只有逐项核实图例、编号、装置边界和独立白底后才可补完草稿。看不到图时不可代替用户确认。

1. 先看原图和像素尺寸，核对编号、名称与引线。读[同画布编辑](references/same-canvas-edit.md)和[原创任务样例](examples/annotate-job.json)。以原始文件为输入，另存任务 JSON。坐标原点在左上，矩形右边和下边不含在内。不可套用样例坐标。
2. 只在明确的 `regions` 或二值 `mask` 内修改。仅新增用 `restore=none`。旧字覆盖设备时使用严格对齐的无字原图 `restore=clean`。确认底部独立区域只有旧图例和纯色底时，才用 `restore=legend_panel` 重排。用户只改图例时原有编号和线条保留。原图信息不足就列明缺失的底图或对应关系，禁止编造被遮挡的结构。
3. 运行 `python -B -X utf8 scripts/figure.py auto --job <任务.json> --outdir <新目录>`。检查 `edit-check.json` 的 `outside_changed_pixels` 等于 0、原宽高和编号关系，再读回 PNG。交付 `figure.png`、`figure.svg`、`annotations.svg` 及检查结果。图层中的原图是位图。
4. 原始显微图、谱图、热图和测量结果只做授权的标注与排版，不修饰或推测数据。颜色替换与局部放大遵循同画布指南，不能用通用重绘替代实验图。

### 使用三维视图或二维流程图

- 首选[高清素材组合](references/高清素材组合.md)。`python -B -X utf8 scripts/figure.py catalog` 列出 60 类通用设备。指定 `catalog --device 管式炉 --view section` 查看当前视角可见部件与接口。组合任务保留指定版式。只有用户想要通用示意或原始证据支持该构型时才选用模板。
- 按[双语标注](examples/compose-cell.json)或[三设备连接](examples/compose-job.json)制作 JSON。先核对接口含义、方向和剖面，再指定 `设备实例.部件ID`。复杂排版明确写 `side`、`at` 或 `via`。高清示例与正式三维组合给 `demo` 或 `compose` 加 `--require-renders`，或在配置中设 `require_renders=true`。该视角缺图时告知具体设备与视图，列出现有选项。只画有证据的连接。
- 运行 `auto --job <组合.json> --outdir <新目录>`。预渲染图是透明 PNG，标注、管路和图例可编辑。核验 `check.json` 的素材来源和警告。缺素材时矢量投影只能作为示意，明确指出近似遮挡。禁止把预制图组合描述成新建的实验三维模型。
- 纯二维管路图可使用 `python -B -X utf8 scripts/apparatus.py --layout references/装置绘图/模板/loop.json --out work/loop.svg`。参考[六种画法](references/装置绘图/六种画法.md)和[设备图谱](references/装置绘图/设备图谱.md)。

### 新建三维几何或改动视角

先运行 `python -B -X utf8 scripts/figure.py validate-scene --scene <场景.json>`。没有 Blender 也能检查尺寸参数、部件 ID、材质和网格索引。结果 `valid_input` 只代表输入符合格式，渲染和视觉检查另行执行。

用户明确要求重建、旋转、换剖面或输出可编辑三维模型时，先读[模型与 24 种材质](references/device-library-2.0.md)、[可复现工作流](references/装置绘图/可复现工作流.md)。核对尺寸、单位、层序、材质、进出口和真实视角。缺证据的部分标明示意或请用户补充。

按[便携 Blender](references/portable-blender-setup.md)先检测本机。只有使用者确认后才下载便携版。用 `auto --job <任务.json> --outdir <新目录> --model-required` 输出模型和带标注图。另有可信便携程序可显式传 `--blender`。核对网格检查、隐藏锚点和实际成图。保留 `model.blend`、任务 JSON 和检查记录。没有 Blender 时不声称已完成新几何或任意视角渲染。

## 交付与复核

用 `python -B -X utf8 scripts/figure.py check --bundle <输出目录>` 回读目录，`automatic=pass` 表示文件一致性复核通过。待人工复核时 `status=pending` 且退出码为 2，发生校验错误时退出码为 1。单文件审查可用 `check --job <审查.json>`。

问题图先修正再导出到新目录。核对保护区、线条交叉、中文缺字、图例对应、裁边、色彩与印刷尺寸。按[成稿核验](references/成稿核验.md)复核。把自动通过、人工已核与待确认项分开。全部操作默认本地执行，不向第三方上传用户的图片或研究资料。

## 文献检索与成稿核验

1. 从图注或用户说明提取研究对象、图形类型和比较目的。调用 [检索脚本](scripts/find_figures.py) 时把脚本路径解析为技能内的绝对路径。下例以技能根目录为工作目录，使用 Python 3 标准库。多个关键词取交集，可改用 DOI、案例编号或缩短关键词。组合图逐类查找。指定来源期刊时用 `--journal` 加期刊全名或简称。支持 JACS、Angew 或 ANIE（英文国际版）、AM 或 ADMA、CEJ、EES、Joule、AE（Applied Energy）、ACSCat（ACS Catalysis）、AIChE（AIChE Journal）。多刊比较时分刊检索。只指定目标投稿期刊时，仍可借鉴其他期刊同类图。没有 Python 时直接读[期刊索引](references/期刊索引.md)或分类目录。

   能源系统、过程模拟或技术经济分析优先查[专题选图](references/专题选图.md)。用 `--topic` 跨图类筛选，与期刊或关键词组合。命中较少时去掉专题限制再查。专题可重叠。

   ```text
   python -X utf8 scripts/find_figures.py --topic 能源系统 --journal Joule
   python -X utf8 scripts/find_figures.py --topic 过程模拟 --journal AIChE "Aspen Plus"
   python -X utf8 scripts/find_figures.py --topic 技术经济分析 --journal EES 龙卷风图
   python -X utf8 scripts/find_figures.py --journal "Applied Energy" 模型验证
   python -X utf8 scripts/find_figures.py --journal "ACS Catalysis" Sobol
   python -X utf8 scripts/find_figures.py XRD 精修
   python -X utf8 scripts/find_figures.py CFD 温度场
   python -X utf8 scripts/find_figures.py CYCLE-02
   python -X utf8 scripts/find_figures.py --journal JACS Pawley
   python -X utf8 scripts/find_figures.py Angew Rietveld
   python -X utf8 scripts/find_figures.py --journal "Advanced Materials" 原位XRD
   python -X utf8 scripts/find_figures.py CEJ 吸附等温线
   ```

2. 读取命中的分类页，打开对应本地图片，按指定分图查看。对仅在分类层面命中的结果，先核对仪器、方法和比较条件。说明参考的论文、图号和借鉴点。图注链接、许可及来源见分类页和 [案例索引](references/案例索引.jsonl)。
3. 对调度图核对时间顺序、权重及功率与能量的区别。对过程模拟检查物性模型、物流编号和实测与计算的对应。对经济图核查币种与价格年、功能单位、基准情景、区间含义及负值。依据[专题选图](references/专题选图.md)选择适合的核查项。
4. 按用户当次范围提供参考、审阅或改图。参考图提供布局和表达思路。用户自己的数据、原始影像和统计定义决定图中证据。信息不全时标明待核项，保留可验证的原始数值、单位、样品与图例对应关系。若图面与图注的单位或定义冲突，分别列出原文并回查方法、勘误和原始记录。未核清前不据此改写用户数据。
5. 有目标期刊时核查对应稿型与阶段的官方指南。明确区分案例中可借鉴的画法和期刊明文要求。实际交付改图时按成稿尺寸回读导出结果，核对修改前后科学含义。用户只要参考案例时，直接给查到的案例和适用条件。
