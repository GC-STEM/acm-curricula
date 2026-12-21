"""Export a private, direct-only mapping review and coverage diagnostic."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from export_curricula import write_csv
from validate_mappings import external_key, load_index, mapping_errors, schema_errors

ROOT = Path(__file__).resolve().parents[1]
Json = dict[str, Any]


def direct_summary(records: list[Json]) -> Json:
    """Never roll up children, cross-references or candidate claims as coverage."""
    reviewed = [r for r in records if r["status"] == "reviewed"]
    result: Json = {
        "assertions": len(records),
        "candidate_assertions": len(records) - len(reviewed),
        "reviewed_assertions": len(reviewed),
        "link_status": "reviewed_link"
        if reviewed
        else "candidate_only"
        if records
        else "no_direct_assertion",
    }
    for relation in ("covers", "assesses"):
        levels = {r["coverage"] for r in reviewed if r["relation"] == relation}
        # Multiple partial assertions are NOT automatically full coverage.
        result[f"reviewed_{relation}_levels"] = "; ".join(sorted(levels))
    return result


def build_reports(
    mapping: Json, index: dict[str, Json]
) -> tuple[list[Json], list[Json], list[Json]]:
    by_target: dict[str, list[Json]] = defaultdict(list)
    by_external: dict[tuple[str, str, str], list[Json]] = defaultdict(list)
    manifest = {
        external_key(e["reference"]): e for e in mapping.get("external_entities", [])
    }
    review = []
    for record in mapping["assertions"]:
        target_id = record["curriculum_reference"]["qualified_id"]
        target = index[target_id]
        ext = record["external_reference"]
        key = external_key(ext)
        by_target[target_id].append(record)
        by_external[key].append(record)
        manifest.setdefault(
            key,
            {
                "reference": ext,
                "text": "",
                "parent_entity_id": None,
                "identifier_origin": "",
            },
        )
        review.append(
            {
                "assertion_id": record["id"],
                **target,
                "source_skill_levels": "; ".join(target["source_skill_levels"]),
                **{f"external_{k}": v for k, v in ext.items()},
                "external_text": manifest[key]["text"],
                "relation": record["relation"],
                "coverage": record["coverage"],
                "skill_attainment": record["skill_attainment"],
                "mapping_status": record["status"],
                "reviewer": record["reviewer"],
                "evidence": record["evidence"],
                "rationale": record["rationale"],
            }
        )
    targets = [
        {
            **target,
            **direct_summary(by_target[key]),
            "source_skill_levels": "; ".join(target["source_skill_levels"]),
        }
        for key, target in sorted(index.items())
    ]
    external = [
        {
            **entity["reference"],
            "text": entity["text"],
            "parent_entity_id": entity["parent_entity_id"],
            "identifier_origin": entity["identifier_origin"],
            **direct_summary(by_external[key]),
        }
        for key, entity in sorted(manifest.items())
    ]
    return review, targets, external


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument(
        "--output", type=Path, required=True, help="Private output directory"
    )
    args = parser.parse_args()
    mapping = json.loads(args.mapping.read_text(encoding="utf-8-sig"))
    errors = schema_errors(mapping)
    if errors:
        raise ValueError("\n".join(errors))
    index = load_index(args.input)
    errors = mapping_errors(mapping, index)
    if errors:
        raise ValueError("\n".join(errors))
    review, targets, external = build_reports(mapping, index)
    target_columns = [
        "qualified_id",
        "kind",
        "ka_id",
        "ku_id",
        "parent_qualified_id",
        "core",
        "text",
        "source_id",
        "source_line",
        "source_anchor",
        "source_sha256",
        "status",
        "source_skill_levels",
        "skill_coverage",
    ]
    external_columns = [
        "system",
        "entity_id",
        "entity_kind",
        "version",
        "source_locator",
        "source_sha256",
        "repository_url",
    ]
    count_columns = [
        "assertions",
        "candidate_assertions",
        "reviewed_assertions",
        "link_status",
        "reviewed_covers_levels",
        "reviewed_assesses_levels",
    ]
    out = args.output
    write_csv(
        out / "assertion-review.csv",
        [
            "assertion_id",
            *target_columns,
            *[f"external_{c}" for c in external_columns],
            "external_text",
            "relation",
            "coverage",
            "skill_attainment",
            "mapping_status",
            "reviewer",
            "evidence",
            "rationale",
        ],
        review,
    )
    write_csv(out / "target-coverage.csv", target_columns + count_columns, targets)
    write_csv(
        out / "external-coverage.csv",
        external_columns
        + ["text", "parent_entity_id", "identifier_origin"]
        + count_columns,
        external,
    )
    groups = Counter(
        (r["ka_id"], r["kind"], r["core"] or "", r["link_status"]) for r in targets
    )
    write_csv(
        out / "target-coverage-summary.csv",
        ["ka_id", "kind", "core", "link_status", "count"],
        [
            {"ka_id": k[0], "kind": k[1], "core": k[2], "link_status": k[3], "count": n}
            for k, n in sorted(groups.items())
        ],
    )
    report = {
        "mapping_id": mapping["mapping_id"],
        "scope": "collected CS2023 records; direct assertions only",
        "external_scope_declared": "external_entities" in mapping,
        "assertion_status_counts": dict(Counter(r["mapping_status"] for r in review)),
        "target_link_counts": dict(Counter(r["link_status"] for r in targets)),
        "external_link_counts": dict(Counter(r["link_status"] for r in external)),
        "limitations": [
            "No direct assertion does not establish a curriculum gap.",
            "Candidate matches do not establish reviewed coverage or attainment.",
            "Coverage is not inherited across topics, outcomes, cross-references or external hierarchy.",
            "Reviewed covers and assesses levels are separate; partial claims are not summed.",
            "Without a declared external scope, only referenced external entities are counted.",
        ],
    }
    (out / "mapping-summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"{len(review)} assertions; {len(targets)} curriculum records; {len(external)} external entities"
    )


if __name__ == "__main__":
    main()
