# 顶刊论文图参考库

面向化工、材料和能源科研绘图的智能体技能（Agent Skill）。按图形类型查阅 **18 本期刊、133 篇论文的 191 幅主图**。每个案例标明具体分图、可借鉴的布局、容易误读的数据定义，以及原论文与图注链接。

[按专题选图](skills/paper-figure-reference/references/专题选图.md) · [按期刊浏览](skills/paper-figure-reference/references/期刊索引.md) · [浏览全部 23 类图形](skills/paper-figure-reference/references/README.md) · [成稿核验](skills/paper-figure-reference/references/成稿核验.md) · [技能入口](skills/paper-figure-reference/SKILL.md)

## 安装

**复制下面整段话，发给能联网、读写本地文件且支持技能的智能体。**

~~~text
请从 https://github.com/peaceylove810975-source/paper-figure-reference 安装科研绘图技能 paper-figure-reference。
请按当前智能体的安装方式，将仓库里的 skills/paper-figure-reference 整个文件夹放到个人技能目录，保留所有子目录，已有同名技能请勿覆盖。
安装后在新会话中离线验收：明确调用 paper-figure-reference，报告实际加载的 SKILL.md 路径，检索 XRD-04 并打开返回的本地原图和分类页。仅答出论文题名或 DOI 不算通过。
若无法安装，请说明原因和可行的替代步骤。
~~~

安装后可直接说「用 paper-figure-reference 帮我审阅这张实验装置图，检查管路方向和测点，找两篇论文作对照」。如果技能还没出现，重新打开会话或重启客户端。

<details>
<summary>手动安装、各客户端目录与离线使用</summary>

[下载仓库 ZIP](https://github.com/peaceylove810975-source/paper-figure-reference/archive/refs/heads/main.zip) 后解压，打开里面的 `skills` 文件夹。将整个 `paper-figure-reference` 文件夹复制到下表中对应的目录。Codex、DeepSeek Harness 和 OpenCode 在同一主目录、且启用默认发现规则时，可以共用一份 `~/.agents/skills/` 下的副本。Claude Code 使用自己的个人目录。Windows、WSL 和远程会话的主目录可能不同；以实际运行客户端的主目录为准，避免在同一客户端可见的目录里保留多份同名技能。

| 客户端 | 个人技能目录 |
| --- | --- |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/README.zh.md) | `~/.agents/skills/` 或 `~/.dsh/skills/` |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `~/.agents/skills/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/` |
| [OpenCode](https://opencode.ai/docs/skills/) | `~/.agents/skills/` 或 `~/.config/opencode/skills/` |

`~` 表示用户主目录，在 Windows 文件资源管理器中可输入 `%USERPROFILE%` 打开。复制后应能在 `paper-figure-reference` 下直接看到 `SKILL.md`、`agents/`、`references/` 和 `scripts/`。例如 `~/.agents/skills/paper-figure-reference/SKILL.md`。

Codex 用户也可以发送以下指令。

> 请用 $skill-installer 安装 https://github.com/peaceylove810975-source/paper-figure-reference/tree/main/skills/paper-figure-reference 中的技能，明确指定 `~/.agents/skills/` 为目标目录，不覆盖同名副本，安装后报告实际加载的 `SKILL.md` 路径。若无法指定或验证该目录，使用上面的手动安装方法。

运行检索和 SVG 脚本建议使用 Python 3.9 或更高版本。没有 Python 时可直接浏览[图形分类](skills/paper-figure-reference/references/README.md)。如果聊天工具不支持安装技能，可将 `SKILL.md`、相关分类页和所需原图作为附件提供给当前会话。

</details>

## 离线验收

在新的会话中明确调用本技能，要求只使用本地文件，不要上网。每个客户端单独记录客户端版本、运行环境和实际加载路径。手工运行下面的命令可验证检索脚本，但不能替代客户端实际加载的记录。

从实际加载的 `paper-figure-reference` 目录运行：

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
| MICRO-03 | 打开本地原图与分类页。图 1b 的横轴上图为分钟、下图为小时；只有上图从小时更正为分钟。指出本地记录的勘误 DOI `10.1038/s41560-026-02041-6`。 |
| STABLE-02 | 打开本地分类页，说明图 4 的误差棒是均值 ± 标准差（SD），不把图 1b 的时间单位套到图 4。 |

没有 Python 时，可以验证客户端加载和原图/分类页阅读，检索脚本记为未测。离线能核对的是随库保存的证据，不能据此声称已查询出版商最新勘误。脚本未列出勘误只表示索引没有对应记录。

## 2.0 候选：离线科研绘图工具

现有 **191 幅**论文图、检索与设备组装入口保留。2.0 候选新增 [设备、材质与渲染规范](skills/paper-figure-reference/references/device-library-2.0.md)、[原图保真编辑](skills/paper-figure-reference/references/same-canvas-edit.md) 和 [验收工作流](skills/paper-figure-reference/references/装置绘图/可复现工作流.md)。公开示例均为原创通用构型，不使用私人实验图、设备或参数。

从技能目录执行（命令使用本地工具，不会自动安装依赖）：

~~~text
python -X utf8 scripts/figure.py doctor
python -X utf8 scripts/figure.py annotate --job edit-job.json
python -X utf8 scripts/figure.py render --job examples/render-job.json
python -X utf8 scripts/figure.py check --job check-job.json
python -X utf8 scripts/device_library.py --list
python -X utf8 scripts/find_figures.py --topic 高温电化学 电导率
~~~

- 保真编辑同画布，只有授权区域可变；三维重建必须有尺寸、连接和结构证据。渲染用 Blender 4.5 LTS 验证路径，默认 CPU；自动 GPU 探测失败回退 CPU，不把枚举显卡当作实测。
- 三维交付包含 `figure.png`、`figure.svg`、`model.blend`、`model.png`、`job.json`、`check.md`。SVG 的三维模型为底层位图，编号、引线、图例可矢量编辑。
- 新增高温电化学索引标明方法相同、结构相近或仅画法相近；三项目前仅链接，未计入 191 张本地图。
- 自动测试与示例出图不等于所有客户端通过实装验收。请按本页离线验收步骤记录客户端、安装路径、工具日志和样图。

## 科研装置绘图

[可复现科研绘图工作流](skills/paper-figure-reference/references/装置绘图/可复现工作流.md)：检测本地工具，按保真编辑或三维重建选路，统一材质和渲染，并在交付前核对科学信息。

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

本地分类页与图片可离线查阅。原论文、最新勘误和期刊现行要求需联网核实。论文图按出版商或开放存档提供的文件原样保存，各图保留独立署名和许可。请查看相应案例的来源和[许可记录](skills/paper-figure-reference/references/案例索引.jsonl)，其中 17 幅适用 CC BY-NC-ND 4.0。
