"""Portable, read-only search of the bundled figure and bibliographic indexes."""
from __future__ import annotations

import argparse
from collections import Counter
import heapq
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote, unquote


COLLECTION = "学科文献"
SOURCES = {"openalex": "OpenAlex 主主题", "crossref": "Crossref 题名匹配", "figure": "已核图的论文"}
WARNING = "书目命中不证明文中有某种图。引用前回查出版社的正文、图注、版本和许可。"


def add_arguments(parser):
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--papers", action="store_true", help="按 DOI 去重查书目，默认只查有原图的案例")
    view.add_argument("--stats", action="store_true", help="显示离线库的覆盖范围")
    view.add_argument("--list-fields", action="store_true", help="列大类，用 --field 指定大类可列出子学科")
    view.add_argument("--list-plots", action="store_true", help="列当前范围内实有的图形名称和数量")
    parser.add_argument("--field", help="大类名称、别名或编号，如 医学、Engineering、27，也可直接写子学科")
    parser.add_argument("--subfield", help="子学科名称或编号，如 护理管理、Education、3304")
    parser.add_argument("--plot", help="按本地已核图形或标签过滤，如 森林图 或 ROC。可与 --papers 合用")
    parser.add_argument("--distinct-papers", action="store_true", help="仅查本地图例，每个 DOI 只保留一幅，便于跨论文比较")
    parser.add_argument("--since", type=int, help="起始年，包含该年")
    parser.add_argument("--until", type=int, help="截止年，包含该年")
    parser.add_argument("--oa", action="store_true", help="仅保留有开放获取记录或已核开放图源的论文")
    parser.add_argument("--title-only", action="store_true", help="限定关键词命中题名，保留双语词表扩展。需配合 --papers")
    parser.add_argument("--source", choices=sorted(SOURCES), help="书目来源，需配合 --papers")
    form = parser.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true", help="向标准输出写 JSON，未命中时 results 为空")
    form.add_argument("--csl-json", action="store_true", help="将当前结果去重为 CSL-JSON 引用，仅用于 --papers")


def norm(value):
    text = unicodedata.normalize("NFKD", value).casefold()
    return "".join(ch for ch in text if ch.isalnum())


# Only equivalent plot labels belong here. For example, "forest" on its own
# could refer to forestry, and SEM could refer to two very different methods.
PLOT_LABELS = (
    ("森林图", "forest plot"),
    ("漏斗图", "funnel plot"),
    ("热图", "热力图", "heatmap"),
    ("直方图", "histogram"),
    ("箱型图", "箱线图", "箱须图", "box plot"),
    ("散点图", "散点", "scatter", "scatterplot"),
    ("柱形图", "柱状图", "条形图", "bar chart", "bar plot"),
    ("曲面图", "surface plot"),
    ("气泡图", "bubble chart", "bubble plot"),
    ("折线图", "折线", "line chart", "line plot"),
    ("小提琴图", "violin plot", "violin"),
    ("生存曲线", "Kaplan-Meier", "survival curve"),
    ("受试者工作特征曲线", "ROC", "ROC curve"),
    ("混淆矩阵", "confusion matrix"),
    ("流程图", "flow chart", "flow diagram"),
    ("桑基图", "Sankey", "Sankey diagram"),
    ("韦恩图", "维恩图", "Venn diagram"),
    ("三元图", "三角图", "ternary plot", "ternary diagram"),
    ("结构方程", "结构方程模型", "SEM model", "structural equation model"),
    ("扫描电镜", "扫描电子显微镜", "scanning electron microscopy"),
    ("透射电镜", "透射电子显微镜", "transmission electron microscopy", "TEM"),
    ("时间线", "时间轴", "timeline"),
    ("列线图", "nomogram"),
    ("相关矩阵", "correlation matrix", "correlogram"),
    ("火山图", "volcano plot"),
    ("X射线衍射", "XRD"),
    ("X射线光电子能谱", "XPS"),
    ("电化学阻抗谱", "EIS"),
    ("原子力显微镜", "AFM"),
    ("傅里叶变换红外", "FTIR"),
    ("有限元", "FEM", "finite element"),
    ("拉曼", "Raman"),
    ("降维图", "dimensionality reduction"),
)
PLOT_GROUPS = {norm(key): tuple(dict.fromkeys(map(norm, group))) for group in PLOT_LABELS for key in group}


def plot_terms(text):
    """Translate complete chart names first, then intersect separate filters."""
    key = norm(text)
    if key in PLOT_GROUPS:
        return [PLOT_GROUPS[key]]
    terms = [norm(t) for t in text.split()]
    if not all(terms):
        raise ValueError("--plot 需指定有效图形名称")
    return [PLOT_GROUPS.get(t, (t,)) for t in terms]


def doi_token(value):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", unquote(value.strip()), flags=re.I).lower()


def doi_link(doi):
    return "https://doi.org/" + quote(doi, safe="/-._")


def write_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def load_json(path):
    with path.open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def rows(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


# This link and DOI were compared with the publisher's correction notice.
# Do not infer a correction identifier from an arbitrary URL.
CORRECTIONS = {
    "https://www.nature.com/articles/s41560-026-02041-6": "10.1038/s41560-026-02041-6",
}


def with_correction(item):
    key = item.get("correction")
    if key in CORRECTIONS:
        item["correction_doi"] = CORRECTIONS[key]
    return item


def legacy_fields(item):
    result = [{"能源": "21", "化工": "15", "材料": "25"}[s]
              for s in item["fields"] if s in {"能源", "化工", "材料"}]
    if item["type"] in {"EC", "XPS", "XRD", "VIB", "DFT", "THERM", "CAT", "ADS", "KIN"}:
        result.append("16")
    return result


def cases(root):
    for item in rows(root / "案例索引.jsonl"):
        item.setdefault("field_ids", legacy_fields(item))
        item.setdefault("subfields", [])
        yield with_correction(item)
    more = root / COLLECTION / "主图索引.jsonl"
    if more.is_file():
        yield from rows(more)


def resolve(name, choices, message):
    key = norm(name)
    if not key:
        raise ValueError(message + "不能为空")
    for direct in (True, False):
        found = []
        for f in choices:
            names = [f["id"], f["zh"], f["en"]] if direct else f.get("aliases", [])
            if key in map(norm, names):
                found.append(f)
        if len(found) == 1:
            return found[0]["id"]
        if len(found) > 1 and len({f["id"][:2] for f in found}) == 1:
            narrow = [f["id"] for f in found if len(f["id"]) == 4]
            if len(narrow) == 1:
                return narrow[0]
        if found:
            raise ValueError(message + "有多个匹配，请用编号 " +
                             "、".join(f["id"] + " " + f["zh"] for f in found))
    raise ValueError(f"没有匹配的{message} {name}。请先用 --list-fields 查看名称。")


class Scope:
    def __init__(self, root: Path, args: argparse.Namespace):
        self.root = root
        self.directory = root / COLLECTION
        self.args = args
        self.catalog = None
        self.field = self.sub = None
        self.fields = {}
        self.subs = {}
        self.names = {}
        self.plots = []
        if args.limit < 1 or any(y is not None and not 1 <= y <= 9999 for y in (args.since, args.until)):
            raise ValueError("请使用正数上限与有效年份")
        if args.since and args.until and args.since > args.until:
            raise ValueError("--since 不能晚于 --until")
        if args.plot is not None and not norm(args.plot):
            raise ValueError("--plot 需指定一个图形名称")
        if args.distinct_papers and (args.papers or args.stats or args.list_plots or args.list_fields
                                     or args.topic == "高温电化学"):
            raise ValueError("--distinct-papers 仅适用于本地原图检索")
        if args.title_only and not (args.papers and args.keywords):
            raise ValueError("--title-only 需配合 --papers 和题名关键词")
        if (args.csl_json or args.source) and not args.papers:
            raise ValueError("--csl-json 和 --source 仅用于 --papers")
        if args.papers and (args.style or args.topic):
            raise ValueError("--style 和 --topic 仅过滤原图。查论文可使用 --field 或 --plot")
        if args.stats or args.list_fields:
            if (args.keywords or args.journal or args.plot or args.subfield or args.since or args.until or
                    args.style or args.topic or args.oa or (args.stats and args.field)):
                raise ValueError("--stats 为全库概览。--list-fields 只可按 --field 展开")
        if args.list_plots and (args.keywords or args.journal or args.style or args.topic):
            raise ValueError("--list-plots 可按学科、图形和年份筛选")
        if (args.field is not None or args.subfield is not None or args.stats or args.list_fields or
                args.papers or args.list_plots or (self.directory / "目录.json").is_file()):
            self.catalog = load_json(self.directory / "目录.json")
            self.fields = {f["id"]: f for f in self.catalog["fields"]}
            self.subs = {s["id"]: s for f in self.fields.values() for s in f["subfields"]}
            self.names = {k: v["zh"] for k, v in {**self.fields, **self.subs}.items()}
        if args.field is not None:
            # The dedicated --subfield switch provides narrow, unambiguous selection.
            match = resolve(args.field, [*self.fields.values(), *self.subs.values()], "学科") if not args.subfield else resolve(args.field, self.fields.values(), "大类")
            self.field = match[:2]
            self.sub = match if len(match) == 4 else None
        if args.subfield is not None:
            options = self.fields[self.field]["subfields"] if self.field else self.subs.values()
            self.sub = resolve(args.subfield, options, "子学科")
            self.field = self.sub[:2]
        if args.plot:
            self.plots = plot_terms(args.plot)

    def in_range(self, item):
        if self.field and self.field not in item["field_ids"]:
            return False
        if self.sub and self.sub not in item["subfields"]:
            return False
        y = int(item["year"])
        return not ((self.args.since and y < self.args.since) or
                    (self.args.until and y > self.args.until))

    def accept_figure(self, item):
        if not self.in_range(item):
            return False
        if not self.plots:
            return True
        words = [item["type_name"], item["type"], *item["tags"]]
        if "SEM" in item["tags"] and (item["type"] == "MICRO" or
                                      any("电镜" in tag for tag in words)):
            words.append("扫描电镜")
        text = list(map(norm, words))
        return all(any((term == word if term.isascii() and len(term) <= 4 else term in word)
                       for term in choices for word in text) for choices in self.plots)

    def summary(self):
        a = self.args
        if a.stats:
            s = self.catalog["summary"]
            if a.json:
                write_json(s)
            else:
                print(f"{s['fields']} 个大类 · {s['subfields']} 个子学科 · {s['papers']:,} 篇论文（按 DOI 去重）")
                print(f"{s['figures']} 幅已核原图来自 {s['figure_papers']} 篇论文，含原专题 {s['legacy_figures']} 幅。")
                print(f"新图例关联 {s['illustrated_subfields']} 个子学科，每个方向至少 {s['min_figure_papers_per_subfield']} 篇带图论文。")
                print("索引日期", s["as_of"], "·", self.directory / "README.md")
            return True
        if a.list_fields:
            if self.sub:
                entries = [self.subs[self.sub]]
            elif self.field:
                entries = self.fields[self.field]["subfields"]
            else:
                entries = self.fields.values()
            result = [{key: v[key] for key in ("id", "zh", "en", "aliases", "papers", "figures", "figure_papers")} for v in entries]
            if a.json:
                write_json({"count": len(result), "results": result})
            else:
                print("编号  中文名 / English  ·  含跨学科关联，组间不可相加")
                for v in result:
                    print(f"{v['id']}  {v['zh']} / {v['en']}  ·  {v['papers']} 篇，其中 {v['figure_papers']} 篇有原图，共 {v['figures']} 图")
            return True
        if a.list_plots:
            counter = Counter(v["type_name"] for v in cases(self.root) if self.accept_figure(v))
            result = [{"plot": k, "figures": count} for k, count in sorted(counter.items())]
            if a.json:
                write_json({"count": len(result), "results": result})
            elif not result:
                print("没有已核原图。可用相同学科加 --papers 查书目。")
            else:
                for v in result:
                    print(v["plot"], "·", v["figures"], "图")
            return True
        return False

    def export_cases(self, matches, indirect=False, links=()):
        result = []
        for item in matches[:self.args.limit]:
            result.append({**item, "local_image": str(self.root / item["preview"]),
                           "guide_file": str(self.root / item["guide"]), "doi_url": doi_link(item["doi"])})
        write_json({"kind": "figures", "count": len(matches), "category_only": bool(indirect),
                    "distinct_papers": self.args.distinct_papers,
                    "results": result, "links_only": list(links)[:self.args.limit]})

    def search_papers(self, journal_key):
        args = self.args
        target = journal_key(args.journal) if args.journal else None
        topics = load_json(self.directory / "主题.json")
        lexicon = load_json(self.directory / "双语检索词.json")
        query = [build_term(q, lexicon, self.subs) for q in args.keywords]
        figures = {v["id"]: v for v in cases(self.root) if self.accept_figure(v)}
        local_tags = {uid: " ".join([v["type_name"], *v["tags"]])
                      for uid, v in figures.items()}
        if self.field:
            shards = self.fields[self.field]["shards"]
        else:
            shards = self.fields.keys()
        count = 0
        journal_cache = {}
        matches = []
        # Limit memory to the selected top k and one JSONL row at a time.
        for shard in shards:
            if not re.fullmatch(r"[1-9][0-9]", shard):
                raise ValueError("学科分卷编号无效")
            for item in rows(self.directory / "文献" / (shard + ".jsonl")):
                if not self.in_range(item) or (args.source and item["source"] != args.source):
                    continue
                if args.oa and item.get("oa") is not True:
                    continue
                if target:
                    name = item["journal"]
                    if name not in journal_cache:
                        journal_cache[name] = journal_key(name)
                    if journal_cache[name] != target:
                        continue
                linked = [i for i in item.get("cases", []) if i in figures]
                if args.plot and not linked:
                    continue
                topic = topics[item["topic"]][0] if item.get("topic") else ""
                rank = match_paper(item, topic, linked, local_tags, query, args.title_only)
                if rank is None:
                    continue
                score, reasons = rank
                count += 1
                # Prefer direct title/DOI evidence, then reviewed figures, year and DOI.
                ratings = (score, bool(linked), item["year"], item["doi"])
                pair = (ratings, count, item, topic, linked, reasons)
                if len(matches) < args.limit:
                    heapq.heappush(matches, pair)
                elif ratings > matches[0][0]:
                    heapq.heapreplace(matches, pair)
        records = []
        for _, _, item, topic, linked, reasons in sorted(matches, reverse=True):
            entry = {**item, "doi_url": doi_link(item["doi"]), "topic_name": topic,
                     "source_label": SOURCES[item["source"]], "matched_by": reasons,
                     "subjects": [self.names[i] for i in item["field_ids"] + item["subfields"]],
                     "figures": [{"id": i, "plot": figures[i]["type_name"], "fig": figures[i]["fig"],
                                  "preview": figures[i]["preview"], "figure_url": figures[i]["figure_url"],
                                  "local_image": str(self.root / figures[i]["preview"]),
                                  "guide_file": str(self.root / figures[i]["guide"]),
                                  "licence": figures[i]["licence"], "license_label": figures[i]["license_label"]} for i in linked]}
            if item.get("work"):
                entry["source_url"] = "https://openalex.org/" + item["work"]
            elif item["source"] == "crossref":
                entry["source_url"] = "https://api.crossref.org/works/" + quote(item["doi"], safe="/-._")
            records.append(with_correction(entry))
        if args.csl_json:
            write_json([citation(i) for i in records])
        elif args.json:
            write_json({"kind": "papers", "count": count, "notice": WARNING, "results": records})
        else:
            print(f"书目命中 {count} 篇，显示 {len(records)} 篇。{WARNING}")
            if not count:
                print("可检查 --list-fields、减少条件或换用英文题名关键词。")
            for item in records:
                print("\n" + item["title"])
                author = item["authors"][0] + (" 等" if len(item["authors"]) > 1 else "")
                print(f"{author} · {item['journal']} ({item['year']}) · {item['doi_url']}")
                print(item["source_label"], item.get("topic_name") or item.get("query", ""),
                      "·", "、".join(item["subjects"]))
                if item.get("matched_by"):
                    print("匹配依据", "、".join(dict.fromkeys(item["matched_by"])))
                if item["figures"]:
                    print("本地图", "、".join(f"{v['id']} 图 {v['fig']} {v['plot']}" for v in item["figures"]))
                if item.get("correction"):
                    print("勘误（索引记录）", item["correction"], item.get("correction_doi", ""))


def build_term(token, lexicon, subjects):
    if not norm(token):
        raise ValueError("检索词不能为空或仅含符号")
    token = doi_token(token)
    if not norm(token):
        raise ValueError("无法识别的检索词")
    if token.startswith("10.") and "/" in token:
        return token, None, set()
    key = norm(token)
    values = [token]
    # Translate only recognized terms, never unrelated substrings or whole paper titles.
    if key in lexicon:
        values.extend(lexicon[key])
    ids = {v["id"] for v in subjects.values()
           if key in map(norm, [v["zh"], v["en"], *v.get("aliases", [])])
           and not (key in lexicon and key in map(norm, v.get("aliases", []))
                    and norm(v["en"]) not in map(norm, lexicon[key]))}
    phrases = []
    for text in dict.fromkeys(values):
        words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text))
        if not words:
            continue
        pattern = r"[\W_]*".join(re.escape(word) for word in words)
        if words[0].isascii():
            pattern = r"(?<![A-Za-z0-9])" + pattern
        if words[-1].isascii():
            if len(words[-1]) > 3 and words[-1].isalpha() and not words[-1].lower().endswith("s"):
                pattern += "s?"
            pattern += r"(?![A-Za-z0-9])"
        phrases.append(pattern)
    if not phrases:
        raise ValueError("检索词需包含文字或数字")
    return token, re.compile("|".join(phrases), re.I), ids


def match_paper(item, topic, linked, tags, query, title_only=False):
    score = 0
    reasons = []
    for token, expression, ids in query:
        if not title_only and (token == item["doi"].lower() or token.upper() in linked):
            score += 100
            reasons.append("DOI 或编号")
        elif expression is None:
            return None
        elif expression.search(unicodedata.normalize("NFKC", item["title"])):
            score += 10
            reasons.append("题名")
        elif title_only:
            return None
        elif any(expression.search(tags[i]) for i in linked):
            score += 8
            reasons.append("已核图标签")
        elif ids.intersection(item["subfields"]):
            score += 6
            reasons.append("子学科")
        elif topic and expression.search(topic):
            score += 4
            reasons.append("OpenAlex 主题")
        elif expression.search(item["journal"]) or any(expression.search(n) for n in item["authors"]):
            score += 2
            reasons.append("期刊或作者")
        else:
            return None
    return score, reasons


def citation(row):
    # OpenAlex supplies display names, which cannot safely be split into given/family names.
    authors = []
    for name in row["authors"]:
        family, sep, given = name.partition(", ")
        if row["source"] == "crossref" and sep and family and given:
            authors.append({"family": family, "given": given})
        else:
            authors.append({"literal": name})
    return {"id": row["doi"], "type": "article-journal", "title": row["title"],
            "container-title": row["journal"], "author": authors,
            "issued": {"date-parts": [[row["year"]]]}, "DOI": row["doi"], "URL": row["doi_url"]}
