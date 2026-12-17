"""Search the local chemical engineering, materials and energy figure library."""
import argparse
import json
from pathlib import Path
import re
import unicodedata


LIBRARY = Path(__file__).resolve().parents[1] / "references"
JOURNAL_ALIASES = {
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


def relevance(item, terms):
    exact = {normalize(item[key]) for key in ("id", "doi", "type", "type_name")}
    if len(terms) == 1 and terms[0] in exact:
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
        elif any(contains(key, term) for key in category):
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
    args = parser.parse_args()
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
    if not (terms or target or args.topic or args.style) or not all(terms) or args.limit < 1:
        parser.error("请给出有效的关键词、期刊或专题，并设置正数上限。")
    root = args.library.resolve()
    extension = supplemental(root, terms, journal, args.topic) if not args.style else []
    if args.topic == "高温电化学":
        if extension:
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
    for line in index.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        journals.add(item["journal"])
        if target and normalize(item["journal"]) != target:
            continue
        if selected is not None and item["id"] not in selected:
            continue
        rank = relevance(item, terms)
        if rank is not None:
            matches.append((*rank, item))
    if target and not extension and target not in {normalize(name) for name in journals}:
        print("未收录该期刊或无法识别简称。可选期刊有 " + "、".join(sorted(journals)))
        return
    if not matches and extension:
        print_supplemental(extension, args.limit)
        return
    if not matches:
        scope = " / ".join(x for x in (journal, args.topic, args.style) if x)
        print(f"{scope} 未命中全部条件。可缩短关键词或查看 {root / 'README.md'}".strip())
        return
    # Prefer evidence in the actual figure to broad subject vocabulary.
    best = min(row[0] for row in matches)
    matches = [row for row in matches if row[0] == best]
    matches.sort(key=lambda row: (-row[1], selected[row[2]["id"]] if selected else 0))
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
        if item.get("correction"):
            print("勘误（索引记录）", item["correction"])


if __name__ == "__main__":
    main()
