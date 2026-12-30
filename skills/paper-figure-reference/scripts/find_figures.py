"""Search the local cross-disciplinary figure and paper collections."""
import argparse
import json
from pathlib import Path
import re
import unicodedata
import sys

# Works with python -I as well as direct and package invocation.
if __package__:
    from . import literature
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import literature


LIBRARY = Path(__file__).resolve().parents[1] / "references"
JOURNAL_ALIASES = {
    "plosone": "PLOS ONE",
    "plos": "PLOS ONE",
    "ncomms": "Nature Communications",
    "natcommun": "Nature Communications",
    "scirep": "Scientific Reports",
    "jacs": "Journal of the American Chemical Society",
    "jamchemsoc": "Journal of the American Chemical Society",
    "angewandte": "Angewandte Chemie International Edition",
    "angew": "Angewandte Chemie International Edition",
    "anie": "Angewandte Chemie International Edition",
    "angewcheminted": "Angewandte Chemie International Edition",
    "angewandtechemie": "Angewandte Chemie International Edition",
    "am": "Advanced Materials",
    "adma": "Advanced Materials",
    "advmater": "Advanced Materials",
    "cej": "Chemical Engineering Journal",
    "chemengj": "Chemical Engineering Journal",
    "ees": "Energy & Environmental Science",
    "energyenvironsci": "Energy & Environmental Science",
    "joule": "Joule",
    "ae": "Applied Energy",
    "applenergy": "Applied Energy",
    "apenergy": "Applied Energy",
    "appliedenergy": "Applied Energy",
    "acscat": "ACS Catalysis",
    "acscatal": "ACS Catalysis",
    "acscatalysis": "ACS Catalysis",
    "aiche": "AIChE Journal",
    "aichej": "AIChE Journal",
    "aichejournal": "AIChE Journal",
}


def normalize(text):
    value = unicodedata.normalize("NFKC", text).casefold()
    return "".join(char for char in value if char.isalnum())


def journal_key(name):
    key = normalize(name)
    return normalize(JOURNAL_ALIASES.get(key, name))


def contains(text, term):
    if term.isascii() and term.isalpha() and len(term) <= 5:
        return re.search(rf"(?<![a-z]){term}(?![a-z])", text.casefold()) is not None
    return term in normalize(text)


def relevance(item, terms, aliases=()):
    exact = {normalize(item[key]) for key in ("id", "doi", "type", "type_name")}
    if len(terms) == 1 and terms[0] in {normalize(item[k]) for k in ("id", "doi", "type")}:
        return -1, 12
    tags = item["tags"]
    category = item["keywords"] + item["fields"] + [item["type_name"]]
    description = [item[key] for key in ("observation", "title", "journal", "first_author")]
    score = 0
    indirect = 0
    for term in terms:
        if term in exact:
            score += 12
        elif any(term == normalize(tag) for tag in tags):
            score += 8
        elif any(contains(tag, term) for tag in tags):
            score += 6
        elif any(contains(text, term) for text in description):
            score += 4
        elif term in aliases or any(contains(key, term) for key in category):
            indirect += 1
            score += 2
        else:
            return None
    return indirect, score


def supplemental(root, terms, journal, topic):
    path = root / "high-temperature-cases.json"
    if (not path.is_file() or (topic and topic != "高温电化学")
            or (not terms and topic != "高温电化学")):
        return []
    found = []
    for entry in json.loads(path.read_text(encoding="utf-8")):
        if journal and journal_key(journal) != journal_key(entry["journal"]):
            continue
        keys = {normalize(entry["id"]), normalize(entry["doi"])}
        vocabulary = {normalize(w) for w in entry["terms"]}
        if all(term in keys or term in vocabulary for term in terms):
            found.append(entry)
    return sorted(found, key=lambda entry: (entry["tier"], entry["id"]))

def print_supplemental(entries, limit):
    if not entries:
        return
    print("高温电化学补充索引（仅链接，不计入本地图像库；相似不等于同一实验）")
    for entry in entries[:limit]:
        print(f"{entry['id']} · {entry['rank']} · {entry['journal']} 图 {entry['fig']}")
        print("论文", entry["title"])
        print("DOI", entry["doi"])
        print("图源", entry["figure_url"])
        print("许可", entry["license"])
        print("核对", entry["caution"])

def main():
    parser = argparse.ArgumentParser(description="按关键词、DOI 或案例编号查找本地论文图。多个词取交集。")
    parser.add_argument("keywords", nargs="*", help="例如 XRD 精修、Nyquist、CFD 温度、PFD-01")
    parser.add_argument("-j", "--journal", help="期刊全名或简称，如 EES、Joule、AE、ACSCat、AIChE")
    parser.add_argument("-t", "--topic", choices=["能源系统", "过程模拟", "技术经济分析", "科研装置", "高温电化学"],
                        help="跨图形类型筛选专题，可与期刊、关键词组合")
    parser.add_argument("-s", "--style", help="装置画法，例如 扁平、轴测、渲染、半透明、爆炸图、剖面")
    parser.add_argument("--limit", type=int, default=5, help="最多显示的案例数")
    parser.add_argument("--library", type=Path, default=LIBRARY, help="参考库根目录")
    literature.add_arguments(parser)
    args = parser.parse_args()
    root = args.library.resolve()
    if root==LIBRARY.resolve() and (root.parent/"DRAW-EDITION.json").is_file():
        parser.error("当前为 draw 轻量绘图版，未附离线文献库。请用 get_skill.py --edition full --upgrade 补齐，或指定完整库 --library。")
    try:
        scope = literature.Scope(root, args)
        if scope.summary():
            return
        if args.papers:
            scope.search_papers(journal_key)
            return
    except (KeyError, ValueError, OSError, TypeError) as error:
        parser.error(str(error))
    args.keywords = [literature.doi_token(k) if "doi.org/" in k.lower() or k.lower().startswith("doi:") else k
                     for k in args.keywords]
    journal = args.journal
    if journal is None:
        for size in range(min(len(args.keywords), 2), 0, -1):
            prefix = " ".join(args.keywords[:size])
            if normalize(prefix) in JOURNAL_ALIASES:
                journal = prefix
                del args.keywords[:size]
                break
    terms = [normalize(word) for phrase in args.keywords for word in phrase.split()]
    target = journal_key(journal) if journal else ""
    has_filter = bool(scope.field or args.plot or args.since or args.until or args.oa)
    if not (terms or target or args.topic or args.style or has_filter) or not all(terms) or args.limit < 1:
        parser.error("请给出有效的关键词、期刊或专题，并设置正数上限。")
    extension = supplemental(root, terms, journal, args.topic) if not (args.style or has_filter or args.distinct_papers) else []
    if args.topic == "高温电化学":
        if has_filter or args.style:
            parser.error("高温电化学为独立的链接专题，可按关键词或期刊筛选")
        if args.json:
            scope.export_cases([], links=extension)
        elif extension:
            print_supplemental(extension, args.limit)
        else:
            print("高温电化学专题未命中全部条件。")
        return
    index = root / "案例索引.jsonl"
    if not index.is_file():
        parser.error(f"没有找到 {index}，可用 --library 指定参考库目录。")
    selected = None
    style = None
    if args.style:
        style_file = root / "装置绘图" / "画法索引.json"
        if not style_file.is_file():
            parser.error(f"该库缺少装置画法索引 {style_file}")
        styles = json.loads(style_file.read_text(encoding="utf-8-sig"))
        for key, entry in styles.items():
            if normalize(args.style) in {normalize(s) for s in [key, entry["name"], *entry["aliases"]]}:
                style = entry
                break
        if not style:
            parser.error("可选画法有 " + "、".join(v["name"] for v in styles.values()))
        selected = {uid: pos for pos, uid in enumerate(style["cases"])}
    if args.topic:
        topic_path = root / "专题索引.json"
        if not topic_path.is_file():
            parser.error(f"该参考库缺少 {topic_path}，可去掉 --topic 改用关键词。")
        topic_ids = json.loads(topic_path.read_text(encoding="utf-8-sig"))[args.topic]
        if selected is None:
            selected = {uid: pos for pos, uid in enumerate(topic_ids)}
        else:
            selected = {uid: pos for uid, pos in selected.items() if uid in topic_ids}
    matches = []
    journals = set()
    try:
        collection = list(literature.cases(root))
    except (ValueError, OSError, KeyError) as error:
        parser.error(f"无法读取本地原图索引 {error}")
    # Only complete aliases may provide a category-level match. Avoid making
    # every figure in an entire field match a substring in a loose alias.
    lookup = {k: {normalize(a) for a in v.get("aliases", [])}
              for k, v in scope.subs.items()} if terms else {}
    for item in collection:
        journals.add(item["journal"])
        if not scope.accept_figure(item):
            continue
        if target and journal_key(item["journal"]) != target:
            continue
        if selected is not None and item["id"] not in selected:
            continue
        aliases = {a for sid in item["subfields"] for a in lookup.get(sid, ())}
        rank = relevance(item, terms, aliases)
        if rank is not None:
            matches.append((*rank, item))
    if args.json and not matches:
        scope.export_cases([], links=extension)
        return
    if target and not extension and target not in {journal_key(name) for name in journals}:
        print("未收录该期刊或无法识别简称。可选期刊有 " + "、".join(sorted(journals)))
        return
    if not matches and extension:
        print_supplemental(extension, args.limit)
        return
    if not matches:
        label = " / ".join(x for x in (args.field, args.subfield, args.plot, journal, args.topic, args.style) if x)
        print(f"{label} 未命中全部条件。可缩短关键词、用 --list-plots 查看图形，或用 --papers 查书目。".strip())
        return
    # Prefer evidence in the actual figure to broad subject vocabulary.
    best = min(row[0] for row in matches)
    matches = [row for row in matches if row[0] == best]
    matches.sort(key=lambda row: (-row[1], selected[row[2]["id"]] if selected else 0))
    if args.distinct_papers:
        # Keep the highest-ranked matching figure of each article before truncation.
        unique = {}
        for row in matches:
            unique.setdefault(row[2]["doi"].casefold(), row)
        matches = list(unique.values())
    if args.json:
        scope.export_cases([x[2] for x in matches], best > 0, extension)
        return
    if args.distinct_papers:
        print("每个 DOI 只显示一幅匹配度最高的图。")
    if best > 0:
        print("部分关键词仅匹配分类。以下是邻近案例，方法与实验条件须逐幅确认。")
    print_supplemental(extension, args.limit)
    print(f"匹配 {len(matches)} 幅，显示 {min(len(matches), args.limit)} 幅")
    if style:
        print("画法", style["name"], "·", style["purpose"])
        print("模板", root / "装置绘图" / "模板" / style["template"])
        if "frame" in style:
            print("Blender 帧", style["frame"], "·", root / "装置绘图" / "模板" / style["preview"])
    for _, _, item in matches[:args.limit]:
        print(f"\n{item['id']}  {item['type_name']}  {item['journal']} ({item['year']}) 图 {item['fig']} {item['panel']}")
        if style:
            print("重点看", style["cases"][item["id"]])
        print("论文", item["title"])
        print("DOI", item["doi"])
        print(item["observation"])
        print("借鉴", item["takeaway"])
        print("核对", item["caution"])
        print("分类", root / item["guide"])
        print("原图", root / item["preview"])
        print("图注", item["figure_url"])
        print("许可", item["license_label"], item["licence"])
        if item.get("correction"):
            print("勘误（索引记录）", item["correction"], item.get("correction_doi", ""))


if __name__ == "__main__":
    main()
