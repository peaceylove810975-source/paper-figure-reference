---
name: paper-figure-reference
description: 为化工、材料、能源领域的论文图查找文献案例，审阅、优化或重绘科研图。支持实验装置、反应器、设备剖面、半透明透视、轴测、爆炸图、三维渲染、可编辑 SVG 流程图与化工设备素材。也适用于能源调度、Aspen Plus 过程模拟、技术经济分析、表征谱图及统计图。
---

# 顶刊论文图参考库

以本文件所在目录为技能根目录。先按用户图形类型定位案例，再看完整原图和对应分图。资料随技能保存在 [分类目录](references/README.md)，验收依据见[成稿核验](references/成稿核验.md)。

## 装置绘图

统一入口先执行 `python -X utf8 scripts/figure.py doctor`。同画布局部保真、视觉优化分别用 `annotate --job …`（[操作指南](references/same-canvas-edit.md)），三维重建用 `render --job …`。先核对用户允许的改动和装置证据；保真区域、源材料和渲染结果未经验证不得标为通过。60 个通用装置（含 12 种剖切）和 24 种材质参考[模型和材质库](references/device-library-2.0.md)。

先读[可复现科研绘图工作流](references/装置绘图/可复现工作流.md)。用本地能力检测选择原图保真标注、二维绘图或 Blender 三维重建。未经授权不重画原图；缺少几何证据不补造装置。交付前回读实际导出图，并记录材质、结构、遮挡、标注与渲染的验收结果。

遇到实验平台、设备或管路示意图，先读[装置绘图](references/装置绘图/README.md)。用[六种画法](references/装置绘图/六种画法.md)定位文献与具体分图，用[设备图谱](references/装置绘图/设备图谱.md)找独立 SVG。下列命令从技能根目录执行，输出到用户项目的新文件。

~~~text
python -X utf8 scripts/find_figures.py --topic 科研装置 --style 半透明
python -X utf8 scripts/find_figures.py --style 爆炸图 --journal "ACS Catalysis"
python -X utf8 scripts/apparatus.py 换热器
python -X utf8 scripts/apparatus.py --layout references/装置绘图/模板/loop.json --out work/loop.svg
~~~

改图时先按用户证据确认结构、接口、回流、测点和可见边界。模板只示范画法，不能据此补造设备内部。按项目修改布局、零件和标注，交付可编辑源文件、预览及待确认项。三维模板用 Blender 打开，使用 1、2、3 帧切换三种静态画法。没有 Blender 时可查看预览和编辑矢量模板，说明尚未渲染的部分。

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
