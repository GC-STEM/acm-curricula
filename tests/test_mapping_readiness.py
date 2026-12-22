"""Offline regressions for mapping integrity and conservative reporting."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export_curricula import qualify_relationships, source_ku_ids
from export_mappings import build_reports, direct_summary
from validate_mappings import mapping_errors, schema_errors


class MappingReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        sha = "a" * 64
        self.ref = {
            "system": "example",
            "entity_id": "course:lo1",
            "entity_kind": "module_learning_objective",
            "version": "1",
            "source_locator": "Example paragraph 1",
            "source_sha256": "b" * 64,
            "repository_url": None,
        }
        self.target = {
            "qualified_id": "cs2023:AI-Test:1",
            "kind": "topic",
            "ka_id": "AI",
            "ku_id": "AI-Test",
            "parent_qualified_id": "cs2023:AI-Test",
            "core": "cs_core",
            "text": "Synthetic",
            "source_sha256": sha,
            "status": "reviewed",
            "source_skill_levels": ["Explain"],
            "skill_coverage": "direct_table",
        }
        self.index = {self.target["qualified_id"]: self.target}
        self.record = {
            "id": "a1",
            "curriculum_reference": {
                "qualified_id": self.target["qualified_id"],
                "kind": "topic",
                "source_sha256": sha,
            },
            "external_reference": self.ref,
            "relation": "supports",
            "coverage": "unknown",
            "skill_attainment": "unknown",
            "evidence": "Synthetic evidence.",
            "status": "candidate",
            "reviewer": None,
            "rationale": "Synthetic rationale.",
        }
        self.mapping = {
            "schema_version": "1.0.0",
            "mapping_id": "synthetic",
            "description": "Synthetic mapping",
            "external_entities": [
                {
                    "reference": self.ref,
                    "text": "Example LO",
                    "parent_entity_id": None,
                    "identifier_origin": "local",
                }
            ],
            "assertions": [self.record],
        }

    def test_manifest_and_duplicate_validation(self) -> None:
        self.assertEqual(schema_errors(self.mapping), [])
        self.assertEqual(mapping_errors(self.mapping, self.index), [])
        duplicate = deepcopy(self.record)
        duplicate["id"] = "a2"
        self.mapping["assertions"].append(duplicate)
        self.assertTrue(
            any(
                "Duplicate mapping pair" in e
                for e in mapping_errors(self.mapping, self.index)
            )
        )
        self.mapping["assertions"].pop()
        self.mapping["external_entities"][0]["parent_entity_id"] = self.ref["entity_id"]
        self.assertTrue(
            any(
                "cyclic external parent" in e
                for e in mapping_errors(self.mapping, self.index)
            )
        )

    def test_direct_status_does_not_inherit_or_claim_coverage(self) -> None:
        child = {
            **self.target,
            "qualified_id": "cs2023:AI-Test:1.a",
            "parent_qualified_id": self.target["qualified_id"],
        }
        self.index[child["qualified_id"]] = child
        absent = deepcopy(self.mapping["external_entities"][0])
        absent["reference"]["entity_id"] = "course:lo2"
        self.mapping["external_entities"].append(absent)
        self.record["relation"] = "covers"
        self.record["coverage"] = "full"  # Still only a candidate claim.
        review, targets, external = build_reports(self.mapping, self.index)
        self.assertEqual(len(review), 1)
        self.assertEqual(targets[0]["link_status"], "candidate_only")
        self.assertEqual(targets[0]["reviewed_covers_levels"], "")
        self.assertEqual(targets[1]["link_status"], "no_direct_assertion")
        self.assertEqual(external[1]["link_status"], "no_direct_assertion")
        self.assertEqual(review[0]["source_skill_levels"], "Explain")
        self.assertEqual(review[0]["skill_attainment"], "unknown")
        reviewed_partial = {**self.record, "status": "reviewed", "coverage": "partial"}
        assessed = {**reviewed_partial, "relation": "assesses"}
        stats = direct_summary([reviewed_partial, reviewed_partial, assessed])
        self.assertEqual(stats["reviewed_covers_levels"], "partial")
        self.assertEqual(stats["reviewed_assesses_levels"], "partial")

    def test_external_manifest_exact_reference(self) -> None:
        self.record["external_reference"] = {**self.ref, "source_sha256": "c" * 64}
        self.assertTrue(
            any("manifest" in e for e in mapping_errors(self.mapping, self.index))
        )

    def test_planned_coverage_separate_from_observed_and_legacy(self) -> None:
        planned = {
            **self.record,
            "status": "reviewed",
            "reviewer": "Example reviewer",
            "relation": "covers",
            "coverage": "partial",
            "coverage_basis": "planned",
        }
        observed = {
            **planned,
            "coverage": "full",
            "coverage_basis": "observed_delivery",
        }
        unspecified = {k: v for k, v in planned.items() if k != "coverage_basis"}
        stats = direct_summary([planned, observed, unspecified])
        self.assertEqual(stats["reviewed_planned_covers_levels"], "partial")
        self.assertEqual(
            stats["reviewed_covers_by_basis"],
            '{"observed_delivery": ["full"], "planned": ["partial"], "unspecified": ["partial"]}',
        )
        self.mapping["assertions"] = [planned]
        self.assertEqual(schema_errors(self.mapping), [])
        self.assertEqual(
            mapping_errors(self.mapping, self.index, require_reviewed=True), []
        )
        planned["skill_attainment"] = "develop"
        self.assertTrue(
            any(
                "observed attainment" in e
                for e in mapping_errors(self.mapping, self.index)
            )
        )
        planned["coverage_basis"] = "observed_attainment"
        self.assertEqual(mapping_errors(self.mapping, self.index), [])

    def test_source_relationship_resolution(self) -> None:
        relations = [
            {
                "type": "source_cross_reference",
                "from_id": "AI-Test:1",
                "to_id": "AL-Test",
            },
            {
                "type": "source_cross_reference",
                "from_id": "AI-Test:1",
                "to_id": "SDF-Test",
            },
            {
                "type": "source_cross_reference",
                "from_id": "AI-Test:1",
                "to_id": "XX-Unknown",
            },
        ]
        self.index["cs2023:AL-Test"] = {"kind": "knowledge_unit"}
        qualify_relationships(relations, self.index, {"AI", "AL", "SDF"}, None)
        self.assertEqual(
            [r["target_status"] for r in relations],
            ["collected", "unverified_target", "unverified_target"],
        )
        qualify_relationships(
            relations, self.index, {"AI", "AL", "SDF"}, {"AL-Test", "SDF-Test"}
        )
        self.assertEqual(
            [r["target_status"] for r in relations],
            ["collected", "not_collected", "invalid_target"],
        )
        self.assertEqual(relations[1]["to_qualified_id"], "cs2023:SDF-Test")

    def test_heading_verification_pins_source_bytes(self) -> None:
        raw = b"<html><body><h3>AI-Test: Synthetic</h3><h3>SDF-Test: Synthetic</h3></body></html>"
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.html"
            source.write_bytes(raw)
            self.assertEqual(
                source_ku_ids(source, hashlib.sha256(raw).hexdigest()),
                {"AI-Test", "SDF-Test"},
            )
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                source_ku_ids(source, "b" * 64)

    def test_outcome_group_not_assessable(self) -> None:
        self.target["kind"] = "outcome_group"
        self.record["curriculum_reference"]["kind"] = "outcome_group"
        self.record["relation"] = "assesses"
        self.record["coverage"] = "partial"
        self.assertTrue(
            any(
                "not an assessable" in e
                for e in mapping_errors(self.mapping, self.index)
            )
        )


if __name__ == "__main__":
    unittest.main()
