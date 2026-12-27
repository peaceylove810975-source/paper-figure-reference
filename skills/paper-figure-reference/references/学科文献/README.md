# 跨学科论文图与书目

[按任务选图](按任务选图.md) · [按图形找原图](图形导航.md) · [收录方法与许可](收录方法.md) · [原版专题](../README.md) · [回到 Skill](../../SKILL.md)

**67,664 篇论文**按 DOI 去重，覆盖 26 个大类、252 个子学科。书目用于定位论文，不提供全文。**712 幅本地原图**来自 556 篇论文，其中 191 幅保留在原专题，521 幅带新增的逐图说明。新图例关联 252 个子学科。点击下表的学科名可直接浏览。每个方向至少关联 2 篇不同 DOI 的带图论文。

## 根据任务选择入口

| 要做的事 | 从哪里开始 | 如何核对 |
| --- | --- | --- |
| 保留原有照片或装置图，只改编号和图例 | [实物照片引线案例 L22-10](学科/22.md#l22-10) | 零件名称以用户提供的表为准。只改授权区域，复核原图保护区差异 |
| 建立三维剖面或装配步骤 | [工程技术](学科/22.md)和[地球与行星科学](学科/19.md) | 对齐视角、剖切面、接口及比例尺。缺少的结构依据单列 |
| 为真实数据选择图形 | 先确定研究单位、配对、分组、时间、分母、单位与误差含义，再看学科页 | 读图中所见、可借鉴的画法和使用前核对三项。没有原始数值时不虚构散点或误差 |
| 定位论文或整理引文 | 加 `--papers`，用年份、期刊和学科缩小范围 | DOI、期刊和作者用于追溯。题名相似不足以证明文中采用某图或支持某结论 |
| 一个学科没有合适的图 | 查同一研究问题的邻近图形，另外给出同学科书目 | 分别标明方法参照与学科证据。若需要特定原图，读取论文或取得用户提供的授权文件 |

在技能目录执行。下列命令只读本地索引，不访问网络，不使用 Blender，也不要求安装图像处理库。

```sh
python -B -X utf8 scripts/find_figures.py --stats
python -B -X utf8 scripts/find_figures.py --subfield 1208 --distinct-papers --limit 2
python -B -X utf8 scripts/find_figures.py --list-fields --field 社会科学
python -B -X utf8 scripts/find_figures.py --field 医学 --plot 森林图
python -B -X utf8 scripts/find_figures.py --field 工程 --plot 装配 --json
python -B -X utf8 scripts/find_figures.py --subfield 人工智能 --list-plots
python -B -X utf8 scripts/find_figures.py --papers --field 计算机 深度学习 --since 2020 --oa
python -B -X utf8 scripts/find_figures.py --papers --subfield 3304 教育公平 --title-only
python -B -X utf8 scripts/find_figures.py --papers --subfield 3304 --limit 5 --csl-json
python -B -X utf8 scripts/find_figures.py --papers "digital humanities" --source crossref --limit 3
python -B -X utf8 scripts/find_figures.py --papers 10.1002/anie.202509209 --json
python -B -X utf8 scripts/find_figures.py XRD-04
```

- 用 `--field` 选大类，`--subfield` 选具体方向。支持编号、中英文名称和部分别名。例如 `--field 33` 覆盖社会科学，`--subfield 3304` 仅查教育学。跨学科题目若查不到，先去掉学科限制，再按研究对象搜索。
- 原图检索可用案例编号、DOI、图名、`--journal`、`--style` 或 `--topic`。`--plot` 只筛选本地已核图形及其标签。`--distinct-papers` 在截取结果前按 DOI 只保留一幅，适合比较不同论文。再加图形或年份限制可能只剩一篇或没有命中。`--list-plots` 列出图名，`--list-fields` 显示检索范围和数量。
- 书目模式用 `--papers`。英文短语用引号合并。多个关键词取交集。收录 915 组常用中英表达，标题以英文为主。没有命中时改用英文短语、DOI 或更少的条件。中文同义词与学科分类都是检索提示。默认按题名、已核图标签、学科、主题、期刊和作者等证据检索。加 `--title-only` 只接受题名含该词或词表中对应表达的记录。缩写可能有多义，例如 `SEM` 可指扫描电镜或结构方程模型。建议同时指定学科，或改用 `--plot 扫描电镜`、`--plot 结构方程`。
- `--since` 和 `--until` 包含起止年。`--source openalex`、`--source crossref`、`--source figure` 分别对应主主题、题名补查和有本地图例的论文。`--oa` 仅保留有开放获取记录的条目，未标明的条目保持未知。
- `--json` 的 `count` 是筛选后总量，`results` 只返回 `--limit` 指定的条数，默认为 5。`matched_by` 列出匹配依据。仅链接类的补充索引单列在 `links_only`。书目和图像分开计数。含 `correction` 的记录需同时读取已知勘误。
- 用 `--papers --csl-json` 输出当前结果的 CSL-JSON 数组，导入文献管理器前核对姓名与出版版本。没有可靠姓、名拆分时保留原姓名，卷、期、页码缺失时不猜。输出为 UTF-8。需要保存时使用能保留 UTF-8 的输出方式。

## 学科目录

| 编号 | 大类 | English | 子学科 | 可查论文 | 带图论文 | 可查原图 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 11 | [农业与生物科学](学科/11.md) | Agricultural and Biological Sciences | 11 | 2,775 | 29 | 35 |
| 12 | [艺术与人文](学科/12.md) | Arts and Humanities | 13 | 1,836 | 28 | 31 |
| 13 | [生物化学、遗传学与分子生物学](学科/13.md) | Biochemistry, Genetics and Molecular Biology | 14 | 4,205 | 29 | 31 |
| 14 | [商业、管理与会计](学科/14.md) | Business, Management and Accounting | 9 | 1,574 | 22 | 23 |
| 15 | [化学工程](学科/15.md) | Chemical Engineering | 6 | 1,059 | 142 | 206 |
| 16 | [化学](学科/16.md) | Chemistry | 6 | 2,275 | 66 | 77 |
| 17 | [计算机科学](学科/17.md) | Computer Science | 11 | 2,817 | 49 | 57 |
| 18 | [决策科学](学科/18.md) | Decision Sciences | 4 | 808 | 16 | 19 |
| 19 | [地球与行星科学](学科/19.md) | Earth and Planetary Sciences | 8 | 1,429 | 20 | 27 |
| 20 | [经济学、计量经济与金融](学科/20.md) | Economics, Econometrics and Finance | 3 | 1,005 | 15 | 15 |
| 21 | [能源](学科/21.md) | Energy | 5 | 1,335 | 148 | 209 |
| 22 | [工程技术](学科/22.md) | Engineering | 16 | 9,103 | 39 | 57 |
| 23 | [环境科学](学科/23.md) | Environmental Science | 11 | 3,050 | 22 | 25 |
| 24 | [免疫学与微生物学](学科/24.md) | Immunology and Microbiology | 5 | 757 | 11 | 12 |
| 25 | [材料科学](学科/25.md) | Materials Science | 8 | 3,780 | 106 | 138 |
| 26 | [数学](学科/26.md) | Mathematics | 10 | 1,860 | 36 | 42 |
| 27 | [医学](学科/27.md) | Medicine | 42 | 13,367 | 96 | 115 |
| 28 | [神经科学](学科/28.md) | Neuroscience | 8 | 1,533 | 16 | 20 |
| 29 | [护理学](学科/29.md) | Nursing | 4 | 595 | 12 | 13 |
| 30 | [药理学、毒理学与药剂学](学科/30.md) | Pharmacology, Toxicology and Pharmaceutics | 4 | 520 | 11 | 14 |
| 31 | [物理与天文学](学科/31.md) | Physics and Astronomy | 8 | 2,836 | 24 | 33 |
| 32 | [心理学](学科/32.md) | Psychology | 7 | 1,907 | 17 | 19 |
| 33 | [社会科学](学科/33.md) | Social Sciences | 22 | 5,374 | 68 | 75 |
| 34 | [兽医学](学科/34.md) | Veterinary | 2 | 233 | 5 | 6 |
| 35 | [口腔医学](学科/35.md) | Dentistry | 4 | 592 | 10 | 15 |
| 36 | [健康相关专业](学科/36.md) | Health Professions | 11 | 1,549 | 29 | 35 |

同一论文可跨学科检索，但只存一次。表中各行因交叉归类不能直接求和。学科编号沿用 OpenAlex 学科树，中文译名与别名由本库整理。7 组同名英文方向补充了 Clinical、Medical 或 Social 等限定。原英文名保留在 `source_en` 与别名中，若只使用原名，可用上级大类或编号消除歧义。分卷按第一归属保存，跨学科查询会检查相关分卷。

[机器可读目录](目录.json) · [图例索引](主图索引.jsonl) · [主题名称](主题.json) · [双语词表](双语检索词.json) · [数据批次](来源.json)
