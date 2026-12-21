"""Regression tests for the Word HTML parser and manual adjudication."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from collect_curricula import apply_decisions, apply_patch
from parsers.cs2023 import (
    classification,
    expand_rows,
    marker,
    mixed_skill_levels,
    parse_catalog,
    parse_ka,
    parse_unit,
    read_html,
)
from validate_curricula import semantic_errors
from validate_mappings import mapping_errors


class ParserTests(unittest.TestCase):
    def test_word_numbering_and_outcomes(self) -> None:
        html = b"""<html><body><h3><a name="ku"></a>AI-Test: Synthetic example</h3>
        <p>CS Core:</p><p style="mso-list:l2 level1 lfo1"><![if !supportLists]><span>1. </span><![endif]>A topic</p>
        <p style="mso-list:l2 level2 lfo1">a. Subtopic</p><p>Non-core:</p>
        <p style="mso-list:l2 level1 lfo1">2. Optional topic</p><p>Illustrative Learning Outcomes:</p>
        <p style="mso-list:l3 level1 lfo1">1. Explain the topic.</p></body></html>"""
        doc = read_html(html)
        issues = []
        result = parse_unit(doc.blocks[0], doc.blocks[1:], issues)
        self.assertEqual(
            [t["id"] for t in result["topics"]],
            ["AI-Test:1", "AI-Test:1.a", "AI-Test:2"],
        )
        self.assertEqual(result["topics"][1]["parent_id"], "AI-Test:1")
        self.assertEqual(result["topics"][2]["core"], "non_core")
        self.assertEqual(result["learning_outcomes"][0]["id"], "AI-Test:LO:1")
        self.assertEqual(issues, [])

    def test_rowspan(self) -> None:
        doc = read_html(
            b'<html><body><table><tr><td rowspan="2">3</td><td>A</td></tr><tr><td>B</td></tr></table></body></html>'
        )
        rows = expand_rows(doc.tables[0])
        self.assertIs(rows[0][0], rows[1][0])
        self.assertEqual(rows[1][1].text, "B")

    def test_cross_references_require_report_ku_headings(self) -> None:
        html = b"""<html><body><h3>AI-Test: Synthetic example</h3>
        <p>CS Core:</p><p>1. AI-powered and ML-powered tools, DALL-E, NP-Complete, and SDF-Practices (See also: XX-Unknown)</p></body></html>"""
        doc = read_html(html)
        issues = []
        data = parse_unit(
            doc.blocks[0],
            doc.blocks[1:],
            issues,
            known_kus={"AI-Test", "SDF-Practices"},
        )
        self.assertEqual(data["topics"][0]["cross_references"], ["SDF-Practices"])
        self.assertIn("AI-powered and ML-powered", data["topics"][0]["text"])
        self.assertIn("XX-Unknown", data["topics"][0]["text"])
        self.assertEqual([i["code"] for i in issues], ["unrecognized-cross-reference"])

    def test_guarded_patch(self) -> None:
        target = {"items": [{"value": None}]}
        apply_patch(
            target,
            {"op": "replace", "path": "/items/0/value", "expected": None, "value": 1},
        )
        self.assertEqual(target["items"][0]["value"], 1)
        with self.assertRaises(ValueError):
            apply_patch(
                target,
                {
                    "op": "replace",
                    "path": "/items/0/value",
                    "expected": None,
                    "value": 2,
                },
            )

    def test_decision_fingerprint(self) -> None:
        with self.assertRaises(ValueError):
            apply_decisions(
                {}, [], {"source_sha256": "a", "decisions": [{"id": "D1"}]}, "b"
            )

    def test_accept_decision(self) -> None:
        issues = [{"id": "test", "status": "open"}]
        decision = {
            "id": "D1",
            "reviewer": "Reviewer",
            "date": "2026-01-01",
            "rationale": "Source is blank",
            "source_locator": "test fixture",
            "issue_ids": ["test"],
            "action": "accept_source",
            "patches": [],
        }
        apply_decisions(
            {}, issues, {"source_sha256": "a", "decisions": [decision]}, "a"
        )
        self.assertEqual(issues[0]["status"], "resolved")

    def test_annotated_core_classification(self) -> None:
        self.assertEqual(classification("CS Core: (See also: XX-Example)"), "cs_core")

    def test_visible_list_depth_overrides_word_artifact(self) -> None:
        doc = read_html(
            b'<html><body><p style="margin-left:.25in;mso-list:l1 level7 lfo1">1. First</p><p style="margin-left:.5in;mso-list:l2 level1 lfo2">a. Second</p></body></html>'
        )
        self.assertEqual(marker(doc.blocks[0]), (1, "1", "First"))
        self.assertEqual(marker(doc.blocks[1]), (2, "a", "Second"))

    def test_mixed_skill_levels(self) -> None:
        levels, complete = mixed_skill_levels(
            "CS-Core: Apply KA-Core: Apply, Develop, Explain"
        )
        self.assertTrue(complete)
        self.assertEqual(
            levels, {"cs_core": ["Apply"], "ka_core": ["Explain", "Apply", "Develop"]}
        )
        shared, complete = mixed_skill_levels("Apply, Develop, Explain")
        self.assertTrue(complete)
        self.assertEqual(shared["cs_core"], shared["ka_core"])
        partial, complete = mixed_skill_levels("KA-Core: Explain")
        self.assertFalse(complete)
        self.assertEqual(partial["cs_core"], [])
        self.assertEqual(partial["ka_core"], ["Explain"])

    def test_mapping_fingerprint_and_review_gate(self) -> None:
        index = {
            "cs2023:AI-Test": {
                "source_sha256": "a",
                "kind": "knowledge_unit",
                "status": "draft",
            }
        }
        record = {
            "id": "M1",
            "curriculum_reference": {
                "qualified_id": "cs2023:AI-Test",
                "source_sha256": "a",
                "kind": "knowledge_unit",
            },
            "relation": "supports",
            "coverage": "unknown",
            "status": "candidate",
        }
        self.assertEqual(mapping_errors({"assertions": [record]}, index), [])
        self.assertTrue(
            mapping_errors({"assertions": [record]}, index, require_reviewed=True)
        )
        record["status"] = "reviewed"
        self.assertTrue(mapping_errors({"assertions": [record]}, index))

    @unittest.skipUnless(
        os.getenv("CS2023_HTML"), "Set CS2023_HTML to test against the official source"
    )
    def test_actual_report(self) -> None:
        doc = read_html(Path(os.environ["CS2023_HTML"]).read_bytes())
        metadata = parse_catalog(doc)
        result, issues = parse_ka(doc, "AI")
        self.assertEqual(len(metadata["knowledge_areas"]), 17)
        self.assertEqual(len(result["knowledge_units"]), 12)
        self.assertEqual(len(result["dispositions"]), 4)
        self.assertEqual(sum(len(u["topics"]) for u in result["knowledge_units"]), 418)
        self.assertEqual(
            sum(len(u["learning_outcomes"]) for u in result["knowledge_units"]), 99
        )
        self.assertEqual(semantic_errors(result, metadata), [])
        self.assertTrue(any(i["code"] == "ambiguous-skill-row" for i in issues))
        refs = {
            ref
            for unit in result["knowledge_units"]
            for topic in unit["topics"]
            for ref in topic["cross_references"]
        }
        self.assertFalse(refs & {"MDP-solving", "MDP-based", "DALL-E", "ACT-R"})
        self.assertIn("AI-Probability", refs)
        self.assertIn("AL-Foundational", refs)
        self.assertEqual(len(issues), 43)

    @unittest.skipUnless(
        os.getenv("CS2023_HTML"), "Set CS2023_HTML to test against the official source"
    )
    def test_priority_ka_report(self) -> None:
        doc = read_html(Path(os.environ["CS2023_HTML"]).read_bytes())
        metadata = parse_catalog(doc)
        expected = {
            "AL": (5, 148, 78),
            "MSF": (5, 37, 180),
            "SEP": (11, 100, 107),
            "SE": (9, 232, 97),
        }
        for ka, count in expected.items():
            with self.subTest(ka=ka):
                data, issues = parse_ka(doc, ka)
                units = data["knowledge_units"]
                self.assertEqual(
                    (
                        len(units),
                        sum(len(u["topics"]) for u in units),
                        sum(len(u["learning_outcomes"]) for u in units),
                    ),
                    count,
                )
                self.assertEqual(semantic_errors(data, metadata), [])
                self.assertTrue(data["core_topic_rows"])
                if ka == "SE":
                    self.assertEqual(
                        data["hour_reconciliation"]["ka_core"]["detail_basis"],
                        "discrepancy",
                    )
                    self.assertTrue(
                        any(i["code"] == "hour-table-reconciliation" for i in issues)
                    )
                    tool_topic = next(
                        topic
                        for unit in units
                        for topic in unit["topics"]
                        if topic["id"] == "SE-Tools:7"
                    )
                    self.assertIn("ML-powered", tool_topic["text"])
                    self.assertEqual(tool_topic["cross_references"], ["SDF-Practices"])
                    self.assertEqual(len(issues), 42)
                if ka == "MSF":
                    self.assertTrue(any(u["id"] == "MSF-Calculus" for u in units))
                    self.assertTrue(
                        any(g["core"] == "cs_ka_core" for g in data["hour_groups"])
                    )
                    mixed_units = {
                        u["id"]: u
                        for u in units
                        if u["id"] in {"MSF-Discrete", "MSF-Probability"}
                    }
                    self.assertEqual(len(mixed_units), 2)
                    all_levels = ["Apply", "Develop", "Explain"]
                    for ku, cs_levels in (
                        ("MSF-Discrete", all_levels),
                        ("MSF-Probability", ["Apply"]),
                    ):
                        for topic in mixed_units[ku]["topics"]:
                            self.assertEqual(topic["core"], "cs_core")
                            self.assertEqual(topic["skill_levels"], cs_levels)
                            self.assertEqual(
                                topic["skill_levels_by_core"],
                                {"cs_core": cs_levels, "ka_core": all_levels},
                            )
                            for evidence in topic["skill_evidence"]:
                                self.assertEqual(
                                    set(evidence["skill_levels"]), set(cs_levels)
                                )
                                self.assertEqual(
                                    set(evidence["skill_levels_by_core"]["ka_core"]),
                                    set(all_levels),
                                )
                    self.assertEqual(len(issues), 14)
                    self.assertEqual(data["core_hours"]["allocated_cs_core"], 55)
                    self.assertEqual(data["core_hours"]["ka_core"], 145)
                if ka == "AL":
                    self.assertTrue(
                        any(i["code"] == "compound-skill-row" for i in issues)
                    )
                    refs = {
                        ref
                        for unit in units
                        for topic in unit["topics"]
                        for ref in topic["cross_references"]
                    }
                    self.assertFalse(refs & {"NP-Complete", "NP-C"})
                    self.assertIn("MSF-Discrete", refs)
                    self.assertEqual(len(issues), 142)


if __name__ == "__main__":
    unittest.main()
