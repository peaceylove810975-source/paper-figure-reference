# 顶刊论文图参考库

一个面向化工、材料和能源科研绘图的 Codex Skill。按图形类型查阅 **18 本期刊、109 篇论文的 166 幅主图**。每个案例标明具体分图、可借鉴的布局、容易误读的数据定义，以及原论文与图注链接。

[按专题选图](skills/paper-figure-reference/references/专题选图.md) · [按期刊浏览](skills/paper-figure-reference/references/期刊索引.md) · [浏览全部 23 类图形](skills/paper-figure-reference/references/README.md) · [成稿核验](skills/paper-figure-reference/references/成稿核验.md) · [技能入口](skills/paper-figure-reference/SKILL.md)

## 安装

在已获仓库读取权限的设备上，向 Codex 发送以下指令。

> 请用 $skill-installer 安装 https://github.com/peaceylove810975-source/paper-figure-reference/tree/main/skills/paper-figure-reference 中的技能。

手动安装时，把仓库内的 `skills/paper-figure-reference` 整个目录复制到 Codex 的用户技能目录，通常为 `~/.codex/skills/`。保留其中的 `references`、`agents` 和 `scripts`。安装后在下一轮对话中调用。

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
