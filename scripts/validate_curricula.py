"""Validate CS2023 JSON structure, referential integrity, and hours."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from parsers.cs2023 import skill_names

Json = dict[str, Any]
ROOT = Path(__file__).resolve().parents[1]


def semantic_errors(data: Json, metadata: Json) -> list[str]:
    errors: list[str] = []
    entries = [row for row in metadata["knowledge_areas"] if row["id"] == data["id"]]
    if len(entries) != 1:
        return ["KA must appear exactly once in curriculum metadata"]
    entry = entries[0]
    units = data["knowledge_units"]
    if len(units) != entry["knowledge_unit_count"]:
        errors.append("KU count differs from official summary")
    if len({u["id"] for u in units}) != len(units):
        errors.append("Duplicate KU identifiers")
    topics: dict[str, Json] = {}
    outcome_ids: set[str] = set()
    for unit in units:
        if not unit["topics"] or not unit["learning_outcomes"]:
            errors.append(f"Empty topics/outcomes: {unit['id']}")
        for topic in unit["topics"]:
            if topic["id"] in topics:
                errors.append(f"Duplicate topic ID: {topic['id']}")
            topics[topic["id"]] = topic
            if topic["core"] not in {"cs_core", "ka_core", "non_core"}:
                errors.append(f"Unknown core classification: {topic['id']}")
            if not topic["id"].startswith(unit["id"] + ":"):
                errors.append(f"Topic/KU mismatch: {topic['id']}")
            if not topic["text"].strip():
                errors.append(f"Empty topic: {topic['id']}")
        for outcome in unit["learning_outcomes"]:
            if outcome["id"] in outcome_ids:
                errors.append(f"Duplicate outcome ID: {outcome['id']}")
            outcome_ids.add(outcome["id"])
    groups = {g["id"]: g for g in data["hour_groups"]}
    if len(groups) != len(data["hour_groups"]):
        errors.append("Duplicate hour-group IDs")
    rows = {row["id"]: row for row in data.get("core_topic_rows", [])}
    for topic in topics.values():
        parent = topic["parent_id"]
        if parent and (parent not in topics or topics[parent]["core"] != topic["core"]):
            errors.append(f"Invalid topic parent/core: {topic['id']}")
        tier_values: dict[str, set[str]] = {"cs_core": set(), "ka_core": set()}
        mixed = False
        for evidence in topic["skill_evidence"]:
            group = groups.get(evidence["hours_group_id"])
            if group is None or topic["id"] not in group["topic_ids"]:
                errors.append(f"Invalid skill evidence hour group: {topic['id']}")
            if "topic_source_lines" in evidence or "skill_source_lines" in evidence:
                row = rows.get(evidence.get("row_id"))
                topic_lines = evidence.get("topic_source_lines", [])
                skill_lines = evidence.get("skill_source_lines")
                if (
                    row is None
                    or len(row["cells"]) != 5
                    or not topic_lines
                    or skill_lines is None
                    or topic["id"] not in row["linked_topic_ids"]
                    or row.get("hours_group_id") != evidence["hours_group_id"]
                ):
                    errors.append(f"Invalid manual alignment evidence: {topic['id']}")
                else:
                    topic_paragraphs = {
                        p["line"]: p["text"]
                        for p in row["cells"][1]["paragraphs"]
                        if p["text"]
                    }
                    skill_paragraphs = {
                        p["line"]: p["text"]
                        for p in row["cells"][2]["paragraphs"]
                        if p["text"]
                    }
                    if not set(topic_lines) <= set(topic_paragraphs) or not set(
                        skill_lines
                    ) <= set(skill_paragraphs):
                        errors.append(
                            f"Unresolved manual alignment locator: {topic['id']}"
                        )
                    else:
                        skill_raw = " ".join(skill_paragraphs[n] for n in skill_lines)
                        if (
                            evidence["table_text"]
                            != " ".join(topic_paragraphs[n] for n in topic_lines)
                            or evidence["skill_raw"] != skill_raw
                            or evidence["location"]["line"] != topic_lines[0]
                            or set(evidence["skill_levels"])
                            != set(skill_names(skill_raw))
                        ):
                            errors.append(
                                f"Manual alignment differs from pinned source cells: {topic['id']}"
                            )
            if evidence.get("table_core") == "cs_ka_core":
                mixed = True
                scoped = evidence.get("skill_levels_by_core")
                if not isinstance(scoped, dict) or set(scoped) != set(tier_values):
                    errors.append(f"Missing mixed-tier skill evidence: {topic['id']}")
                    continue
                for designation, levels in tier_values.items():
                    levels.update(scoped[designation])
                if set(evidence["skill_levels"]) != set(scoped.get(topic["core"], [])):
                    errors.append(
                        f"Mixed-tier skill evidence is conflated: {topic['id']}"
                    )
        if mixed:
            scoped = topic.get("skill_levels_by_core", {})
            if set(scoped) != set(tier_values) or any(
                set(scoped[key]) != levels for key, levels in tier_values.items()
            ):
                errors.append(
                    f"Mixed-tier topic skill evidence mismatch: {topic['id']}"
                )
            canonical = {
                skill
                for evidence in topic["skill_evidence"]
                for skill in evidence["skill_levels"]
            }
            if set(topic["skill_levels"]) != canonical:
                errors.append(
                    f"Topic skill levels must match its source evidence: {topic['id']}"
                )
    if len(rows) != len(data.get("core_topic_rows", [])):
        errors.append("Duplicate detailed table row IDs")
    for group in groups.values():
        # Unresolved/non-scalar source evidence is structurally valid if explicitly preserved.
        if (group["hours"] is None or not group["topic_ids"]) and not group.get(
            "row_ids"
        ):
            errors.append(
                f"Unresolved hour group without raw source evidence: {group['id']}"
            )
        for row_id in group.get("row_ids", []):
            if row_id not in rows or rows[row_id].get("hours_group_id") != group["id"]:
                errors.append(
                    f"Hour group row reference mismatch: {group['id']} / {row_id}"
                )
        for topic_id in group["topic_ids"]:
            if topic_id not in topics or (
                topics[topic_id]["core"] != group["core"]
                and not (
                    group["core"] == "cs_ka_core"
                    and topics[topic_id]["core"] in {"cs_core", "ka_core"}
                )
            ):
                errors.append(
                    f"Hour group topic/core mismatch: {group['id']} / {topic_id}"
                )
    for row in rows.values():
        for topic_id in row["linked_topic_ids"]:
            if topic_id not in topics:
                errors.append(f"Unknown linked row topic: {row['id']} / {topic_id}")
        if row.get("hours_group_id") and row["hours_group_id"] not in groups:
            errors.append(f"Unknown row hour group: {row['id']}")
    for unit in units:
        outcome_ids_in_unit = {r["id"] for r in unit["learning_outcomes"]}
        for outcome in unit["learning_outcomes"]:
            if (
                outcome.get("parent_id")
                and outcome["parent_id"] not in outcome_ids_in_unit
            ):
                errors.append(f"Unknown outcome parent: {outcome['id']}")
    allocated = sum(
        (u.get("core_hours", {}).get("allocated_cs_core") or 0) for u in units
    )
    shared = sum(
        h["hours"]
        for u in units
        for h in u.get("core_hours", {}).get("shared_cs_core", [])
    )
    ka = sum((u.get("core_hours", {}).get("ka_core") or 0) for u in units)
    if allocated != entry["cs_core_hours"] or ka != entry["ka_core_hours"]:
        errors.append("KU hour allocation does not equal official KA summary")
    # A source-level discrepancy must remain in the review queue; it does not make the preservation schema invalid.
    if "hour_reconciliation" not in data:
        if (
            sum(g["hours"] or 0 for g in groups.values() if g["core"] == "cs_core")
            != allocated + shared
        ):
            errors.append(
                "Core-topic table CS hours do not equal allocated plus shared CS hours"
            )
        if (
            sum(g["hours"] or 0 for g in groups.values() if g["core"] == "ka_core")
            != ka
        ):
            errors.append("Core-topic table KA hours do not equal allocated KA hours")
    else:
        for designation, own_key, gross_key in (
            ("cs_core", "allocated_cs_core", "gross_cs_core"),
            ("ka_core", "ka_core", "gross_ka_core"),
        ):
            info = data["hour_reconciliation"][designation]
            own = sum(u.get("core_hours", {}).get(own_key) or 0 for u in units)
            gross = sum(u.get("core_hours", {}).get(gross_key) or 0 for u in units)
            scalar = sum(
                g["hours"] or 0 for g in groups.values() if g["core"] == designation
            )
            if (
                info["overview_allocated"],
                info["overview_gross"],
                info["detail_scalar_sum"],
            ) != (own, gross, scalar):
                errors.append(
                    f"Hour reconciliation record is inconsistent: {designation}"
                )
    if data["id"] == "AI" and (allocated, shared, ka) != (12, 4, 18):
        errors.append(
            "AI final report benchmark hours mismatch (12 allocated, 4 shared, 18 KA)"
        )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument("--require-reviewed", action="store_true")
    parser.add_argument(
        "--schema-only",
        action="store_true",
        help="Validate tracked schemas and source/catalog metadata without private data",
    )
    args = parser.parse_args()
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-not-found]
    except ImportError:
        print(
            "Install JSON Schema validation dependency: python -m pip install -r requirements-dev.txt",
            file=sys.stderr,
        )
        return 2
    if args.schema_only:
        errors = schema_only_errors(Draft202012Validator)
        for error in errors:
            print(error, file=sys.stderr)
        print(f"Tracked schema/metadata validation: {len(errors)} errors")
        return int(bool(errors))
    base = args.input
    folder = base / "curricula" / "cs2023"
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
    source = json.loads((folder / "sources.json").read_text(encoding="utf-8-sig"))
    checks = [
        (base / "catalog" / "catalog.json", ROOT / "catalog" / "schema.json"),
        (folder / "metadata.json", ROOT / "schemas" / "metadata.schema.json"),
        (folder / "sources.json", ROOT / "schemas" / "sources.schema.json"),
    ]
    records = []
    for entry in metadata["knowledge_areas"]:
        if entry["inventory_status"] == "not_collected":
            continue
        ka = entry["id"].lower()
        ka_folder = folder / "knowledge-areas" / ka
        checks.extend(
            [
                (ka_folder / f"{ka}.json", ROOT / "schemas" / "cs2023.schema.json"),
                (ka_folder / "review.json", ROOT / "schemas" / "review.schema.json"),
            ]
        )
        data = json.loads((ka_folder / f"{ka}.json").read_text(encoding="utf-8-sig"))
        review = json.loads((ka_folder / "review.json").read_text(encoding="utf-8-sig"))
        records.append((entry, data, review))
    errors: list[str] = []
    for path, schema_path in checks:
        instance = json.loads(path.read_text(encoding="utf-8-sig"))
        schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        Draft202012Validator.check_schema(schema)
        for error in Draft202012Validator(schema).iter_errors(instance):
            errors.append(f"{path}: {list(error.path)} {error.message}")
    open_count = 0
    for entry, data, review in records:
        errors.extend(
            f"{entry['id']}: {error}" for error in semantic_errors(data, metadata)
        )
        errors.extend(
            f"{entry['id']}: {error}"
            for error in review_errors(data, review, source, entry)
        )
        open_count += review["open_count"]
        if args.require_reviewed and (
            review["open_count"] or data["inventory_status"] != "reviewed"
        ):
            errors.append(f"{entry['id']}: inventory not ready for promotion")
    if not records:
        errors.append("No collected KAs to validate")
    for error in errors:
        print(error, file=sys.stderr)
    print(
        f"{len(records)} KAs; {len(errors)} validation errors; {open_count} open review items"
    )
    return int(bool(errors))


def schema_only_errors(validator: Any) -> list[str]:
    errors: list[str] = []
    for path in sorted((ROOT / "schemas").glob("*.schema.json")) + [
        ROOT / "catalog" / "schema.json"
    ]:
        validator.check_schema(json.loads(path.read_text(encoding="utf-8-sig")))
    checks = [
        (ROOT / "catalog" / "catalog.json", ROOT / "catalog" / "schema.json"),
        (
            ROOT / "curricula" / "cs2023" / "metadata.json",
            ROOT / "schemas" / "metadata.schema.json",
        ),
        (
            ROOT / "curricula" / "cs2023" / "sources.json",
            ROOT / "schemas" / "sources.schema.json",
        ),
    ]
    checks.extend(
        (path, ROOT / "schemas" / "decisions.schema.json")
        for path in (ROOT / "curricula" / "cs2023" / "knowledge-areas").glob(
            "*/decisions.json"
        )
    )
    for path, schema_path in checks:
        schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        instance = json.loads(path.read_text(encoding="utf-8-sig"))
        errors.extend(
            f"{path.name}: {list(e.path)} {e.message}"
            for e in validator(schema).iter_errors(instance)
        )
    return errors


def review_errors(data: Json, review: Json, source: Json, entry: Json) -> list[str]:
    errors: list[str] = []
    if (
        review["source_sha256"] != data["source_sha256"]
        or source["sources"][0]["sha256"] != data["source_sha256"]
    ):
        errors.append("Source fingerprint mismatch")
    if review["open_count"] != sum(i["status"] == "open" for i in review["issues"]):
        errors.append("Review open count mismatch")
    if (
        review["inventory_status"] != data["inventory_status"]
        or entry["inventory_status"] != data["inventory_status"]
    ):
        errors.append("Inconsistent inventory statuses")
    if data["inventory_status"] == "reviewed" and (
        review["open_count"] or review["semantic_errors"]
    ):
        errors.append("Reviewed inventory still has open issues or errors")
    targets = {(i["code"], i["target"]) for i in review["issues"]}
    for designation, info in data.get("hour_reconciliation", {}).items():
        if (
            info["detail_basis"] in {"not_comparable", "discrepancy"}
            and ("hour-table-reconciliation", f"{data['id']}:{designation}")
            not in targets
        ):
            errors.append(f"Unrecorded hour-table discrepancy: {designation}")
    return errors


if __name__ == "__main__":
    sys.exit(main())
