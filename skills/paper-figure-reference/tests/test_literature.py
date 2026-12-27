"""Offline coverage, evidence and command-line compatibility of the public library."""
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "find_figures.py"
REFS = ROOT / "references"
INDEX = REFS / "学科文献"
if str(SCRIPT.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT.parent))
import literature as lib


def run_cli(*args, success=True):
    # Run without site packages from outside the skill. No client or internet required.
    proc = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(SCRIPT), *args],
                          cwd=ROOT.parent, capture_output=True, encoding="utf8", timeout=90)
    if proc.returncode != (0 if success else 2):
        raise AssertionError((args, proc.returncode, proc.stderr[:350]))
    if not success:
        if "Traceback" in proc.stderr:
            raise AssertionError(proc.stderr)
        return proc.stderr
    return proc.stdout


def search(*args):
    return json.loads(run_cli(*args, "--json"))


class SubjectIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = lib.load_json(INDEX / "目录.json")
        cls.subjects = cls.catalog["fields"]
        cls.subs = [s for f in cls.subjects for s in f["subfields"]]

    def test_coverage(self):
        self.assertEqual(search("--stats"), self.catalog["summary"])
        stats = self.catalog["summary"]
        self.assertEqual((len(self.subjects), len(self.subs)), (26, 252))
        self.assertEqual(stats["illustrated_subfields"], len(self.subs))
        self.assertEqual(sum(stats["source_counts"].values()), stats["papers"])
        self.assertEqual(stats["source_counts"]["figure"], stats["figure_papers"])
        self.assertEqual(stats["legacy_figures"], 191)
        self.assertGreaterEqual(stats["min_figure_papers_per_subfield"], 2)
        self.assertGreater(stats["papers"], 60000)
        self.assertGreater(stats["topics"], 3000)
        self.assertEqual(stats["figures"], stats["new_figures"] + 191)
        self.assertEqual(search("--list-fields")["count"], 26)
        self.assertEqual(search("--list-fields", "--field", "Social Sciences")["count"], 22)

    def test_all_subject_names_and_parents(self):
        all_names = [*self.subjects, *self.subs]
        for row in all_names:
            with self.subTest(code=row["id"]):
                for key in ("id", "zh", "en"):
                    self.assertEqual(lib.resolve(row[key], all_names, "学科"), row["id"])
                self.assertGreater(row["figures"], 0)
                self.assertGreater(row["papers"], 0)
        for parent in self.subjects:
            for sub in parent["subfields"]:
                original = sub.get("source_en", sub["en"])
                self.assertEqual(lib.resolve(original, parent["subfields"], "子学科"), sub["id"])

    def test_direct_guide_links(self):
        indexes = {}
        for row in lib.rows(INDEX / "主图索引.jsonl"):
            path = REFS / row["guide"]
            if path not in indexes:
                indexes[path] = path.read_text("utf-8-sig")
            self.assertIn("### " + row["id"] + "\n", indexes[path])
            self.assertIn(row["doi"], indexes[path])
            for code in row["subfields"]:
                group = INDEX / "学科" / (code[:2] + ".md")
                if group not in indexes:
                    indexes[group] = group.read_text("utf-8-sig")
                line = next(s for s in indexes[group].splitlines() if s.startswith("| " + code + " |"))
                self.assertIn(f"{path.name}#{row['id'].lower()}", line)

    def test_all_figure_ids_are_unique_and_readable(self):
        cases = list(lib.cases(REFS))
        self.assertEqual(len(cases), self.catalog["summary"]["figures"])
        self.assertEqual(len(cases), len({v["id"] for v in cases}))
        self.assertEqual(len(cases), len({v["sha256"] for v in cases}))
        for row in cases:
            self.assertTrue((REFS / row["preview"]).is_file())
            self.assertTrue((REFS / row["guide"]).is_file())
            self.assertIn("creativecommons.org", row["licence"])

    def test_all_subfields_have_matching_papers_and_figures(self):
        seen = set()
        counted = {}
        sources = {s["id"]: set() for s in self.subs}
        for case in lib.cases(REFS):
            for key in case["subfields"]:
                sources[key].add(case["doi"].lower())
        for s in self.subs:
            self.assertEqual(len(sources[s["id"]]), s["figure_papers"])
            self.assertGreaterEqual(s["figure_papers"], 2)
        cases = {r["id"]: r for r in lib.cases(REFS)}
        for f in self.subjects:
            for record in lib.rows(INDEX / "文献" / (f["id"] + ".jsonl")):
                doi = record["doi"]
                self.assertNotIn(doi, seen)
                seen.add(doi)
                self.assertTrue(re.fullmatch(r"10\.\d{4,9}/\S+", doi))
                self.assertEqual(record["field_ids"][0], f["id"])
                for key in record["subfields"]:
                    counted[key] = counted.get(key, 0) + 1
                for uid in record.get("cases", []):
                    self.assertEqual(cases[uid]["doi"].lower(), doi)
        self.assertEqual(len(seen), self.catalog["summary"]["papers"])
        self.assertEqual(counted, {s["id"]: s["papers"] for s in self.subs})


class SearchTests(unittest.TestCase):
    def test_comparisons_keep_distinct_sources_before_limiting(self):
        data = search("--subfield", "1208", "--distinct-papers", "--limit", "2")
        self.assertTrue(data["distinct_papers"])
        self.assertEqual(len({x["doi"].lower() for x in data["results"]}), 2)
        self.assertTrue(all("1208" in x["subfields"] for x in data["results"]))
        grouped = search("--list-fields", "--field", "1208")["results"][0]
        self.assertEqual(data["count"], grouped["figure_papers"])
        self.assertGreater(grouped["figures"], data["count"])
        self.assertEqual(search("--subfield", "1208")["count"], grouped["figures"])
        empty = search("--field", "经济学", "--plot", "TEST-MISSING-7845", "--distinct-papers")
        self.assertTrue(empty["distinct_papers"])
        self.assertEqual(empty["count"], 0)
        self.assertEqual(empty["links_only"], [])

    def test_case_and_paper_are_linked(self):
        r = search("L22-10")["results"][0]
        self.assertIn("引线", r["type_name"])
        self.assertIn("22", r["field_ids"])
        self.assertTrue(Path(r["local_image"]).is_file())
        self.assertTrue(Path(r["guide_file"]).is_file())
        p = search("--papers", "--field", "22", r["doi_url"])
        self.assertEqual(p["count"], 1)
        self.assertEqual(p["results"][0]["source"], "figure")
        self.assertIn(r["id"], [f["id"] for f in p["results"][0]["figures"]])

    def test_legacy_doi_and_correction(self):
        doi = "10.1002/anie.202509209"
        paper = search("--papers", "--field", "化学", "https://doi.org/" + doi.upper())
        self.assertEqual(paper["count"], 1)
        self.assertIn("XRD-04", paper["results"][0]["cases"])
        self.assertEqual(search("XRD-04")["results"][0]["doi"], doi)
        micro = search("MICRO-03")["results"][0]
        self.assertEqual(micro["correction"], "https://www.nature.com/articles/s41560-026-02041-6")
        self.assertEqual(micro["correction_doi"], "10.1038/s41560-026-02041-6")
        linked = search("--papers", "--source", "figure", micro["doi"])["results"][0]
        self.assertEqual(linked["correction_doi"], micro["correction_doi"])
        self.assertNotIn("correction_doi", paper["results"][0])

    def test_selected_bilingual_and_crossover(self):
        for name, code in [("教育", "3304"), ("AI", "1702"), ("天文学", "3103"),
                           ("Medical Biochemistry", "2704"), ("Biochemistry", "1303")]:
            with self.subTest(name=name):
                result = search("--field", name)
                self.assertGreater(result["count"], 0)
                self.assertTrue(all(code in x["subfields"] for x in result["results"]))
        self.assertIn("2704", search("--field", "医学", "--subfield", "Biochemistry")["results"][0]["subfields"])

    def test_only_real_charts_can_match_a_plot_filter(self):
        a = search("--plot", "森林图", "--field", "医学", "--limit", "30")
        b = search("--plot", "forest plot", "--field", "Medicine", "--limit", "30")
        self.assertGreater(a["count"], 1)
        self.assertEqual(a, b)
        self.assertEqual(search("--field", "林学", "--plot", "森林图")["count"], 0)
        rows = search("--papers", "--plot", "森林图", "--field", "医学", "--limit", "30")["results"]
        self.assertTrue(rows)
        self.assertTrue(all(r["source"] == "figure" and r["figures"] for r in rows))
        self.assertEqual({i["id"] for r in rows for i in r["figures"]}, {x["id"] for x in a["results"]})
        self.assertEqual(search("--papers", "--field", "医学", "--plot", "森林图",
                                "--source", "openalex")["count"], 0)

    def test_sem_disambiguated_by_its_long_name(self):
        micro = search("--plot", "扫描电镜", "--limit", "40")["results"]
        stats = search("--plot", "结构方程", "--limit", "40")["results"]
        self.assertTrue(micro and stats)
        self.assertIn("MICRO-01", {v["id"] for v in micro})
        self.assertFalse({v["id"] for v in micro}.intersection(v["id"] for v in stats))

    def test_year_oa_and_source(self):
        r = search("--papers", "--field", "教育", "--source", "openalex", "--since", "2017",
                   "--until", "2025", "--oa", "--limit", "3")
        self.assertGreater(r["count"], 3)
        self.assertEqual(len(r["results"]), 3)
        for v in r["results"]:
            self.assertTrue(2017 <= v["year"] <= 2025)
            self.assertTrue(v["oa"])
            self.assertIn("3304", v["subfields"])
            self.assertTrue(v["source_url"].startswith("https://openalex.org/W"))
            self.assertFalse(v["figures"])
        self.assertEqual(search("--papers", "--field", "教育", "--source", "crossref", "--oa")["count"], 0)

    def test_title_only_and_lexicon(self):
        for field, term in [("教育", "教育公平"), ("经济学", "劳动力市场"), ("计算机", "深度学习")]:
            with self.subTest(field=field):
                r = search("--papers", "--field", field, term, "--title-only")
                self.assertGreater(r["count"], 0)
                self.assertTrue(all(v["matched_by"] == ["题名"] for v in r["results"]))

    def test_citation_export_has_usable_authors_and_no_invented_pages(self):
        rows = json.loads(run_cli("--papers", "--field", "社会科学", "--source", "openalex",
                                  "--limit", "2", "--csl-json"))
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["DOI"], row["id"])
            self.assertIn("literal", row["author"][0])
            self.assertNotIn("page", row)
            self.assertTrue(row["URL"].startswith("https://doi.org/"))
            self.assertIsInstance(row["issued"]["date-parts"][0][0], int)

    def test_no_match_does_not_fabricate_sources(self):
        for q in (["--field", "护理", "nonexistent573x"], ["--papers", "--subfield", "3304", "10.0000/not-available-test"]):
            r = search(*q)
            self.assertEqual((r["count"], r["results"]), (0, []))
        self.assertEqual(json.loads(run_cli("--papers", "--subfield", "3304", "--since", "3000", "--csl-json")), [])

    def test_invalid_combinations(self):
        for args in (["--papers", "--distinct-papers"], ["--distinct-papers", "--stats"],
                     ["--list-plots", "--distinct-papers"], ["--topic", "高温电化学", "--distinct-papers"],
                     ["--field", "无此学科"], ["--field", "医学", "--subfield", "3304"],
                     ["--subfield", "0000"], ["--stats", "--field", "工程"], ["--plot", "?"],
                     ["--since", "2024", "--until", "2020"], ["--title-only", "教育"],
                     ["--papers", "--title-only"], ["--source", "openalex"], ["--csl-json"],
                     ["--papers", "--style", "爆炸图"], ["--list-plots", "--journal", "JACS"],
                     ["--papers", "--field", "医学", "???"]):
            with self.subTest(args=args):
                self.assertIn("error:", run_cli(*args, success=False))


if __name__ == "__main__":
    unittest.main()
