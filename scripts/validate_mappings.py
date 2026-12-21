"""Validate mapping assertions against version-qualified CS2023 draft IDs."""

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
        common = {
            "source_sha256": data["source_sha256"],
            "status": data["inventory_status"],
        }
        records = [(data["id"], "knowledge_area")]
        for unit in data["knowledge_units"]:
            records.append((unit["id"], "knowledge_unit"))
            records.extend((topic["id"], "topic") for topic in unit["topics"])
            records.extend(
                (
                    item["id"],
                    "outcome_group"
                    if item.get("role") == "group"
                    else "learning_outcome",
                )
                for item in unit["learning_outcomes"]
            )
        for record_id, kind in records:
            qualified = f"cs2023:{record_id}"
            if qualified in index:
                raise ValueError(
                    f"Duplicate version-qualified curriculum ID: {qualified}"
                )
            index[qualified] = {**common, "kind": kind}
    return index


def mapping_errors(
    mapping: Json, index: dict[str, Json], *, require_reviewed: bool = False
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for record in mapping["assertions"]:
        record_id = record["id"]
        if record_id in seen:
            errors.append(f"Duplicate mapping ID: {record_id}")
        seen.add(record_id)
        ref = record["curriculum_reference"]
        target = index.get(ref["qualified_id"])
        if target is None:
            errors.append(f"Unknown curriculum reference: {ref['qualified_id']}")
            continue
        if (ref["source_sha256"], ref["kind"]) != (
            target["source_sha256"],
            target["kind"],
        ):
            errors.append(f"Source fingerprint or entity kind mismatch: {record_id}")
        if record["status"] == "reviewed" and not record.get("reviewer"):
            errors.append(
                f"Reviewed assertion requires an identified reviewer: {record_id}"
            )
        if record["status"] == "reviewed" and target["status"] != "reviewed":
            errors.append(
                f"Reviewed assertion depends on a draft curriculum record: {record_id}"
            )
        if record["coverage"] == "full" and record["relation"] == "related":
            errors.append(
                f"Related-only assertion cannot establish full coverage: {record_id}"
            )
        if require_reviewed and record["status"] != "reviewed":
            errors.append(f"Unreviewed assertion: {record_id}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()
    mapping = json.loads(args.mapping.read_text(encoding="utf-8-sig"))
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-not-found]
    except ImportError:
        print(
            "Install validation dependencies: python -m pip install -r requirements-dev.txt",
            file=sys.stderr,
        )
        return 2
    schema = json.loads(
        (ROOT / "schemas" / "mapping.schema.json").read_text(encoding="utf-8-sig")
    )
    Draft202012Validator.check_schema(schema)
    errors = [
        f"{list(e.path)}: {e.message}"
        for e in Draft202012Validator(schema).iter_errors(mapping)
    ]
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
