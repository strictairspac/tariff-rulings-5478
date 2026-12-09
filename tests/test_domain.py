from copy import deepcopy
from unittest import TestCase

from app.domain.contracts import BASE, DEMOS, OTHER_POLICY, POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.terminology import compile_glossary, extract
from app.domain.workflow import apply


class RulingSearchTests(TestCase):
    def setUp(self):
        self.rows = deepcopy(RECORDS)
        self.context = {"actor": "demo-viewer", "generation": 1}

    def query(self, **change):
        return evaluate({**BASE, **change}, self.rows, POLICY, self.context)

    def write(self, command, values):
        result = apply(command, values, self.rows, POLICY, self.context)
        changes = {row["id"]: row for row in result.get("changes", [])}
        self.rows = [changes.pop(row["id"], row) for row in self.rows] + list(changes.values())
        return result

    def test_examples_include_foreign_title_and_historical_revision(self):
        for sample, expected in DEMOS:
            self.assertEqual(next(iter(evaluate(sample, self.rows, POLICY, self.context)["items"]), {}).get("id"), expected)
        self.assertEqual(self.query(language="en")["items"][0]["title"], "Returnable empty cable reel")

    def test_exact_term_uses_word_boundary_and_long_match(self):
        glossary = compile_glossary(POLICY)
        self.assertEqual([row.concept for row in extract("nonempty ＣＡＢＬＥ-ＲＥＥＬ", glossary)], ["spool"])
        self.assertEqual([row.concept for row in extract("塑料空卷盘", glossary)], ["plastic", "empty"])
        found = extract("cable reel", {**glossary, "cable": "component"})
        self.assertEqual([row.concept for row in found], ["spool"])

    def test_contradictory_goods_are_not_loosened_to_partial_match(self):
        result = self.query(text="empty cable reel 带线")
        self.assertEqual(result["mode"], "clarify_terms")
        self.assertEqual(result["items"], [])

    def test_wrong_jurisdiction_and_expired_direct_id_are_not_rescued(self):
        self.assertEqual(self.query(text="NR-041B", region="south")["items"], [])
        self.assertEqual(self.query(text="NR-041A", on="2026-09-01")["items"], [])
        self.assertEqual(self.query(text="NR-041A", on="2026-08-31")["items"][0]["id"], "NR-041A")

    def test_retirement_keeps_history_and_prevents_same_family_fallback(self):
        self.write("retire_ruling", {"id": "NR-041B", "revision": 2, "on": "2026-10-01"})
        self.assertEqual(self.query(on="2026-09-30")["items"][0]["id"], "NR-041B")
        self.assertEqual(self.query(on="2026-10-01")["items"], [])

    def test_dirty_ruling_dates_do_not_hide_clean_record(self):
        self.rows.append({**self.rows[1], "id": "NR-041Z", "revision": 500, "issued": "2026-12-03"})
        result = self.query()
        self.assertEqual(result["ignored_rulings"], 1)
        self.assertEqual(result["items"][0]["id"], "NR-041B")

    def test_glossary_collision_blocks_release(self):
        context = {"version": "next", "glossary": {**POLICY["glossary"], "empty": ["CABLE REEL"]},
                   "examples": [{"query": BASE, "expected": "NR-041B"}] * 2}
        with self.assertRaisesRegex(ValueError, "ambiguous term"):
            self.write("publish_glossary", context)

    def test_glossary_release_checks_actual_retrieval_in_both_languages(self):
        context = {"version": "next", "glossary": OTHER_POLICY["glossary"], "examples": [
            {"query": BASE, "expected": "NR-041B"},
            {"query": {**BASE, "language": "en", "text": "空置 巻線リール"}, "expected": "NR-041B"},
        ]}
        result = self.write("publish_glossary", context)
        self.assertEqual(result["policy"]["glossary_version"], "next")
        self.assertEqual(result["response"]["validated"], 2)

    def test_superseding_archive_updates_citation_at_day_boundary(self):
        self.write("supersede_ruling", {"id": "NR-041B", "revision": 2, "replacement_id": "NR-041C",
                   "issued": "2026-11-15", "effective": "2026-12-01", "labels": {"en": "Empty reel", "zh": "空绕线盘"},
                   "catalog_number": "ZX-049", "paragraph": "north-archive:15"})
        self.assertEqual(self.query(on="2026-11-30")["items"][0]["id"], "NR-041B")
        item = self.query(on="2026-12-01")["items"][0]
        self.assertEqual((item["id"], item["catalog_number"], item["paragraph"]), ("NR-041C", "ZX-049", "north-archive:15"))

    def test_normalized_empty_glossary_term_fails_validation(self):
        dirty = {**POLICY, "glossary": {**POLICY["glossary"], "spool": ["---"]}}
        with self.assertRaisesRegex(ValueError, "letters or digits"):
            compile_glossary(dirty)
