"""Validate CS2023 JSON structure, referential integrity, and hours."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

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
    for topic in topics.values():
        parent = topic["parent_id"]
        if parent and (parent not in topics or topics[parent]["core"] != topic["core"]):
            errors.append(f"Invalid topic parent/core: {topic['id']}")
        for evidence in topic["skill_evidence"]:
            group = groups.get(evidence["hours_group_id"])
            if group is None or topic["id"] not in group["topic_ids"]:
                errors.append(f"Invalid skill evidence hour group: {topic['id']}")
    for group in groups.values():
        if group["hours"] is None or not group["topic_ids"]:
            errors.append(f"Unresolved hour group: {group['id']}")
        for topic_id in group["topic_ids"]:
            if topic_id not in topics or topics[topic_id]["core"] != group["core"]:
                errors.append(
                    f"Hour group topic/core mismatch: {group['id']} / {topic_id}"
                )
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
    if (
        sum(g["hours"] or 0 for g in groups.values() if g["core"] == "cs_core")
        != allocated + shared
    ):
        errors.append(
            "Core-topic table CS hours do not equal allocated plus shared CS hours"
        )
    if sum(g["hours"] or 0 for g in groups.values() if g["core"] == "ka_core") != ka:
        errors.append("Core-topic table KA hours do not equal allocated KA hours")
    if data["id"] == "AI" and (allocated, shared, ka) != (12, 4, 18):
        errors.append(
            "AI final report benchmark hours mismatch (12 allocated, 4 shared, 18 KA)"
        )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023-ai")
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-not-found]
    except ImportError:
        print(
            "Install JSON Schema validation dependency: python -m pip install -r requirements-dev.txt",
            file=sys.stderr,
        )
        return 2
    base = args.input
    folder = base / "curricula" / "cs2023"
    ai_folder = folder / "knowledge-areas" / "ai"
    checks = [
        (base / "catalog" / "catalog.json", ROOT / "catalog" / "schema.json"),
        (folder / "metadata.json", ROOT / "schemas" / "metadata.schema.json"),
        (folder / "sources.json", ROOT / "schemas" / "sources.schema.json"),
        (ai_folder / "ai.json", ROOT / "schemas" / "cs2023.schema.json"),
        (ai_folder / "review.json", ROOT / "schemas" / "review.schema.json"),
    ]
    errors: list[str] = []
    for path, schema_path in checks:
        instance = json.loads(path.read_text(encoding="utf-8-sig"))
        schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        Draft202012Validator.check_schema(schema)
        for error in Draft202012Validator(schema).iter_errors(instance):
            errors.append(f"{path.name}: {list(error.path)} {error.message}")
    data = json.loads((ai_folder / "ai.json").read_text(encoding="utf-8"))
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    review = json.loads((ai_folder / "review.json").read_text(encoding="utf-8"))
    source = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    errors.extend(semantic_errors(data, metadata))
    if (
        review["source_sha256"] != data["source_sha256"]
        or source["sources"][0]["sha256"] != data["source_sha256"]
    ):
        errors.append("Source fingerprint mismatch")
    if review["open_count"] != sum(i["status"] == "open" for i in review["issues"]):
        errors.append("Review open count mismatch")
    if args.require_reviewed and (
        review["open_count"] or data["inventory_status"] != "reviewed"
    ):
        errors.append(
            "Inventory is not ready for promotion; unresolved review items remain"
        )
    for error in errors:
        print(error, file=sys.stderr)
    print(f"{len(errors)} validation errors; {review['open_count']} open review items")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
