"""Validate mapping assertions against version-qualified CS2023 IDs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Json = dict[str, Any]


def load_index(snapshot: Path) -> dict[str, Json]:
    folder = snapshot / "curricula" / "cs2023"
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8-sig"))
    sources = json.loads((folder / "sources.json").read_text(encoding="utf-8-sig"))
    source_hash = next(
        s["sha256"] for s in sources["sources"] if s["id"] == "cs2023-html"
    )
    index: dict[str, Json] = {}
    for ka in metadata["knowledge_areas"]:
        if ka["inventory_status"] == "not_collected":
            continue
        code = ka["id"].lower()
        data = json.loads(
            (folder / "knowledge-areas" / code / f"{code}.json").read_text(
                encoding="utf-8-sig"
            )
        )
        if (
            data["source_sha256"] != source_hash
            or data["id"] != ka["id"]
            or data["inventory_status"] != ka["inventory_status"]
        ):
            raise ValueError(f"Snapshot metadata/source mismatch: {ka['id']}")
        common = {
            "source_sha256": data["source_sha256"],
            "status": data["inventory_status"],
            "ka_id": ka["id"],
        }
        records = [(data, "knowledge_area", None, None)]
        for unit in data["knowledge_units"]:
            records.append((unit, "knowledge_unit", data["id"], unit["id"]))
            records.extend(
                (topic, "topic", topic["parent_id"] or unit["id"], unit["id"])
                for topic in unit["topics"]
            )
            records.extend(
                (
                    item,
                    "outcome_group"
                    if item.get("role") == "group"
                    else "learning_outcome",
                    item.get("parent_id") or unit["id"],
                    unit["id"],
                )
                for item in unit["learning_outcomes"]
            )
        for record, kind, parent, ku in records:
            qualified = f"cs2023:{record['id']}"
            if qualified in index:
                raise ValueError(
                    f"Duplicate version-qualified curriculum ID: {qualified}"
                )
            index[qualified] = {
                **common,
                "qualified_id": qualified,
                "kind": kind,
                "ku_id": ku,
                "parent_qualified_id": f"cs2023:{parent}" if parent else None,
                "core": record.get("core"),
                "text": record.get("text", record.get("title", "")),
                "source_id": record["location"]["source_id"],
                "source_line": record["location"]["line"],
                "source_anchor": record["location"].get("anchor"),
                "source_skill_levels": record.get("skill_levels", []),
                "source_skill_levels_by_core": record.get(
                    "skill_levels_by_core",
                    {record["core"]: record["skill_levels"]}
                    if record.get("skill_levels")
                    else {},
                ),
                "skill_evidence_row_ids": [
                    e["row_id"]
                    for e in record.get("skill_evidence", [])
                    if e.get("row_id")
                ],
                "skill_coverage": record.get("skill_coverage"),
            }
    parent_kinds = {
        "knowledge_unit": {"knowledge_area"},
        "topic": {"knowledge_unit", "topic"},
        "learning_outcome": {"knowledge_unit", "outcome_group"},
        "outcome_group": {"knowledge_unit", "outcome_group"},
    }
    for key, item in index.items():
        parent = item["parent_qualified_id"]
        visited = {key}
        while parent:
            if parent in visited or parent not in index:
                raise ValueError(f"Missing or cyclic parent: {key}")
            ancestor = index[parent]
            if (
                ancestor["kind"] not in parent_kinds.get(item["kind"], set())
                or ancestor["ka_id"] != item["ka_id"]
                or (ancestor["ku_id"] and ancestor["ku_id"] != item["ku_id"])
            ):
                raise ValueError(f"Invalid parent kind or scope: {key}")
            visited.add(parent)
            item = ancestor
            parent = item["parent_qualified_id"]
    return index


def external_key(ref: Json) -> tuple[str, str, str]:
    return (ref["system"], ref["version"], ref["entity_id"])


def mapping_errors(
    mapping: Json, index: dict[str, Json], *, require_reviewed: bool = False
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    pairs: set[tuple[tuple[str, str, str], str, str]] = set()
    references: dict[tuple[str, str, str], Json] = {}
    entities: dict[tuple[str, str, str], Json] = {}
    for entity in mapping.get("external_entities", []):
        key = external_key(entity["reference"])
        if key in entities:
            errors.append(f"Duplicate external entity: {key}")
        entities[key] = entity
    for key, entity in entities.items():
        visited = {key}
        parent = entity["parent_entity_id"]
        while parent is not None:
            parent_key = (key[0], key[1], parent)
            if parent_key not in entities or parent_key in visited:
                errors.append(f"Missing or cyclic external parent: {key}")
                break
            visited.add(parent_key)
            parent = entities[parent_key]["parent_entity_id"]
    for record in mapping["assertions"]:
        record_id = record["id"]
        if record_id in seen:
            errors.append(f"Duplicate mapping ID: {record_id}")
        seen.add(record_id)
        ref = record["curriculum_reference"]
        # Legacy documents without an external manifest remain valid.
        external = record.get("external_reference")
        if external is not None:
            key = external_key(external)
            pair = (key, ref["qualified_id"], record["relation"])
            if pair in pairs:
                errors.append(f"Duplicate mapping pair and relation: {record_id}")
            pairs.add(pair)
            if key in references and references[key] != external:
                errors.append(f"Conflicting external reference: {record_id}")
            references[key] = external
            if "external_entities" in mapping and (
                key not in entities or entities[key]["reference"] != external
            ):
                errors.append(
                    f"Assertion does not match external entity manifest: {record_id}"
                )
        target = index.get(ref["qualified_id"])
        if target is None:
            errors.append(f"Unknown curriculum reference: {ref['qualified_id']}")
            continue
        if (ref["source_sha256"], ref["kind"]) != (
            target["source_sha256"],
            target["kind"],
        ):
            errors.append(f"Source fingerprint or entity kind mismatch: {record_id}")
        if (
            record["status"] == "reviewed"
            and not (record.get("reviewer") or "").strip()
        ):
            errors.append(
                f"Reviewed assertion requires an identified reviewer: {record_id}"
            )
        if record["status"] == "reviewed" and target["status"] != "reviewed":
            errors.append(
                f"Reviewed assertion depends on a draft curriculum record: {record_id}"
            )
        if record["coverage"] == "full" and record["relation"] not in {
            "covers",
            "assesses",
        }:
            errors.append(f"Full coverage requires covers or assesses: {record_id}")
        if (
            record.get("coverage_basis", "unspecified")
            not in {"unspecified", "observed_attainment"}
            and record.get("skill_attainment", "unknown") != "unknown"
        ):
            errors.append(
                f"Skill attainment requires observed attainment evidence: {record_id}"
            )
        if ref["kind"] == "outcome_group" and record["relation"] in {
            "covers",
            "assesses",
        }:
            errors.append(f"Outcome group is not an assessable outcome: {record_id}")
        if require_reviewed and record["status"] != "reviewed":
            errors.append(f"Unreviewed assertion: {record_id}")
    return errors


def schema_errors(mapping: Json) -> list[str]:
    from jsonschema import Draft202012Validator  # type: ignore[import-not-found]

    schema = json.loads(
        (ROOT / "schemas" / "mapping.schema.json").read_text(encoding="utf-8-sig")
    )
    Draft202012Validator.check_schema(schema)
    return [
        f"{list(e.path)}: {e.message}"
        for e in Draft202012Validator(schema).iter_errors(mapping)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()
    mapping = json.loads(args.mapping.read_text(encoding="utf-8-sig"))
    try:
        errors = schema_errors(mapping)
    except ImportError:
        print(
            "Install validation dependencies: python -m pip install -r requirements-dev.txt",
            file=sys.stderr,
        )
        return 2
    if not errors:
        errors.extend(
            mapping_errors(
                mapping, load_index(args.input), require_reviewed=args.require_reviewed
            )
        )
    for error in errors:
        print(error, file=sys.stderr)
    print(
        f"{len(mapping.get('assertions', []))} mapping assertions; {len(errors)} errors"
    )
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
