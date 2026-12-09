---
name: paper-figure-reference
description: 为化工、材料、能源领域的论文图查找顶刊案例，或根据原图和图注审阅、优化、重排或重绘科研图。按期刊、图形与专题查找能源系统与调度、Aspen Plus 化工过程模拟、模型验证、技术经济分析、成本与敏感性、显微与谱图、热分析、电化学、性能、机理和统计分布等案例。
---

# 顶刊论文图参考库

以本文件所在目录为技能根目录。先按用户图形类型定位案例，再看完整原图和对应分图。资料随技能保存在 [分类目录](references/README.md)，验收依据见[成稿核验](references/成稿核验.md)。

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
