"""Export a version-aware, multi-KA mapping inventory and human review queue."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from parsers.cs2023 import ID, read_html
from validate_mappings import load_index

ROOT = Path(__file__).resolve().parents[1]
Json = dict[str, Any]


def source_ku_ids(source: Path, expected_sha256: str) -> set[str]:
    """Verify the exact report and extract KU heading IDs without collecting KAs."""
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Source fingerprint differs from collected snapshot")
    headings = [
        match.group(1)
        for block in read_html(raw).blocks
        if block.tag == "h3" and (match := ID.fullmatch(block.text))
    ]
    if len(headings) != len(set(headings)):
        raise ValueError("Duplicate source KU headings")
    return set(headings)


def qualify_relationships(
    relationships: list[Json],
    index: dict[str, Json],
    ka_ids: set[str],
    source_kus: set[str] | None,
) -> None:
    """Distinguish valid uncollected targets from unverified or invalid targets."""
    for relation in relationships:
        source = f"cs2023:{relation['from_id']}"
        target = f"cs2023:{relation['to_id']}"
        expected_kind = (
            "knowledge_area"
            if relation["type"] == "shared_core_hours"
            else "knowledge_unit"
        )
        expected_from = (
            "knowledge_unit" if expected_kind == "knowledge_area" else "topic"
        )
        if source not in index or index[source]["kind"] != expected_from:
            raise ValueError(f"Invalid relationship origin: {source}")
        target_record = index.get(target)
        if target_record:
            status = (
                "collected"
                if target_record["kind"] == expected_kind
                else "invalid_target"
            )
        elif expected_kind == "knowledge_area":
            status = (
                "not_collected" if relation["to_id"] in ka_ids else "invalid_target"
            )
        elif source_kus is None:
            status = "unverified_target"
        else:
            status = (
                "not_collected" if relation["to_id"] in source_kus else "invalid_target"
            )
        relation.update(
            from_qualified_id=source,
            to_qualified_id=target,
            target_kind=expected_kind,
            target_status=status,
        )


def write_csv(path: Path, columns: list[str], rows: list[Json]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            # Prevent formula execution when source-derived text is opened in a spreadsheet.
            writer.writerow(
                {
                    key: "'" + value
                    if isinstance(value, str)
                    and value.lstrip().startswith(("=", "+", "-", "@"))
                    else value
                    for key, value in row.items()
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument(
        "--output", type=Path, help="Default: exports directory within staging"
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="Exact HTML source for verifying uncollected KU targets",
    )
    args = parser.parse_args()
    edition = args.input / "curricula" / "cs2023"
    metadata = json.loads((edition / "metadata.json").read_text(encoding="utf-8-sig"))
    sources = json.loads((edition / "sources.json").read_text(encoding="utf-8-sig"))
    sha = next(s["sha256"] for s in sources["sources"] if s["id"] == "cs2023-html")
    target_index = load_index(args.input)
    source_kus = source_ku_ids(args.source, sha) if args.source else None
    out = args.output or args.input / "exports"
    topics: list[Json] = []
    outcomes: list[Json] = []
    kus: list[Json] = []
    review_rows: list[Json] = []
    index: list[Json] = []
    relationships: list[Json] = []
    ks: list[Json] = []
    for ka in metadata["knowledge_areas"]:
        if ka["inventory_status"] == "not_collected":
            continue
        folder = edition / "knowledge-areas" / ka["id"].lower()
        data = json.loads(
            (folder / f"{ka['id'].lower()}.json").read_text(encoding="utf-8-sig")
        )
        review = json.loads((folder / "review.json").read_text(encoding="utf-8-sig"))
        common = {
            "ka_id": ka["id"],
            "source_sha256": data["source_sha256"],
            "inventory_status": data["inventory_status"],
        }
        by_id: dict[str, tuple[str, Json]] = {}
        index.append(
            {
                **common,
                "qualified_id": f"cs2023:{ka['id']}",
                "id": ka["id"],
                "kind": "knowledge_area",
                "parent_qualified_id": "",
                "source_line": data["location"]["line"],
            }
        )
        for unit_index, unit in enumerate(data["knowledge_units"]):
            unit_pointer = f"/knowledge_units/{unit_index}"
            by_id[unit["id"]] = (unit_pointer, unit)
            ku_identity = {
                **common,
                "qualified_id": f"cs2023:{unit['id']}",
                "id": unit["id"],
                "kind": "knowledge_unit",
                "parent_qualified_id": f"cs2023:{ka['id']}",
                "source_line": unit["location"]["line"],
            }
            index.append(ku_identity)
            hours = unit.get("core_hours", {})
            kus.append(
                {
                    **ku_identity,
                    "title": unit["title"],
                    "allocated_cs_core": hours.get("allocated_cs_core"),
                    "gross_cs_core": hours.get("gross_cs_core"),
                    "allocated_ka_core": hours.get("ka_core"),
                    "gross_ka_core": hours.get("gross_ka_core"),
                    "cs_core_raw": hours.get("cs_core_raw"),
                    "ka_core_raw": hours.get("ka_core_raw"),
                }
            )
            for topic_index, topic in enumerate(unit["topics"]):
                pointer = f"{unit_pointer}/topics/{topic_index}"
                by_id[topic["id"]] = (pointer, topic)
                parent = topic["parent_id"] or unit["id"]
                identity = {
                    **common,
                    "id": topic["id"],
                    "qualified_id": f"cs2023:{topic['id']}",
                    "kind": "topic",
                    "parent_qualified_id": f"cs2023:{parent}",
                    "source_line": topic["location"]["line"],
                }
                index.append(identity)
                by_core = topic.get(
                    "skill_levels_by_core", {topic["core"]: topic["skill_levels"]}
                )
                topics.append(
                    {
                        **topic,
                        **identity,
                        "ku_id": unit["id"],
                        "skill_levels": "; ".join(topic["skill_levels"]),
                        "cs_core_skill_levels": "; ".join(by_core.get("cs_core", [])),
                        "ka_core_skill_levels": "; ".join(by_core.get("ka_core", [])),
                        "cross_references": "; ".join(topic["cross_references"]),
                    }
                )
                for target in topic["cross_references"]:
                    relationships.append(
                        {
                            **common,
                            "type": "source_cross_reference",
                            "from_id": topic["id"],
                            "to_id": target,
                            "source_line": identity["source_line"],
                        }
                    )
            for outcome_index, outcome in enumerate(unit["learning_outcomes"]):
                by_id[outcome["id"]] = (
                    f"{unit_pointer}/learning_outcomes/{outcome_index}",
                    outcome,
                )
                role = outcome.get("role", "outcome")
                parent = outcome.get("parent_id") or unit["id"]
                identity = {
                    **common,
                    "id": outcome["id"],
                    "qualified_id": f"cs2023:{outcome['id']}",
                    "kind": "outcome_group" if role == "group" else "learning_outcome",
                    "parent_qualified_id": f"cs2023:{parent}",
                    "source_line": outcome["location"]["line"],
                }
                index.append(identity)
                outcomes.append(
                    {**outcome, **identity, "ku_id": unit["id"], "role": role}
                )
        for row_index, row in enumerate(data.get("core_topic_rows", [])):
            by_id[row["id"]] = (f"/core_topic_rows/{row_index}", row)
            ks.append(
                {
                    **common,
                    "row_id": row["id"],
                    "source_line": row["location"]["line"],
                    "mapping_status": row["mapping_status"],
                    "ku_cell": row["cells"][0]["text"],
                    "topic_cell": row["cells"][1]["text"],
                    "skill_cell": row["cells"][2]["text"],
                    "core_cell": row["cells"][3]["text"],
                    "hours_cell": row["cells"][4]["text"],
                    "linked_topic_ids": "; ".join(row["linked_topic_ids"]),
                }
            )
        for group_index, group in enumerate(data["hour_groups"]):
            by_id[group["id"]] = (f"/hour_groups/{group_index}", group)
        for record in data["relationships"]:
            relationships.append(
                {**common, **record, "source_line": record["location"]["line"]}
            )
        for item in review["issues"]:
            pointer, record = by_id.get(item["target"], ("", {}))
            review_rows.append(
                {
                    **item,
                    **common,
                    "source_line": item["location"]["line"],
                    "record_pointer": pointer,
                    "body_text": record.get("text", ""),
                    "table_text": " | ".join(
                        e["table_text"] for e in record.get("skill_evidence", [])
                    )
                    or " | ".join(c["text"] for c in record.get("cells", [])),
                }
            )
    cols = [
        "ka_id",
        "qualified_id",
        "id",
        "kind",
        "parent_qualified_id",
        "source_line",
        "source_sha256",
        "inventory_status",
    ]
    if {row["qualified_id"] for row in index} != set(target_index):
        raise ValueError("Export identifiers differ from canonical mapping index")
    ka_ids = {ka["id"] for ka in metadata["knowledge_areas"]}
    qualify_relationships(relationships, target_index, ka_ids, source_kus)
    if any(r["target_status"] == "invalid_target" for r in relationships):
        raise ValueError("Invalid relationship targets; inspect canonical snapshot")
    if source_kus is not None:
        collected_kus = {
            key.removeprefix("cs2023:")
            for key, row in target_index.items()
            if row["kind"] == "knowledge_unit"
        }
        collected_ka_ids = {
            ka["id"]
            for ka in metadata["knowledge_areas"]
            if ka["inventory_status"] != "not_collected"
        }
        expected_collected = {
            ku for ku in source_kus if ku.split("-", 1)[0] in collected_ka_ids
        }
        if collected_kus != expected_collected:
            raise ValueError("Collected KU identifiers differ from source headings")
    heading_counts = Counter(ku.split("-", 1)[0] for ku in source_kus or set())
    write_csv(
        out / "mapping-targets.csv",
        [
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
            "source_skill_levels_by_core",
            "skill_coverage",
            "skill_evidence_row_ids",
        ],
        [
            {
                **row,
                "source_skill_levels": "; ".join(row["source_skill_levels"]),
                "source_skill_levels_by_core": json.dumps(
                    row["source_skill_levels_by_core"]
                ),
                "skill_evidence_row_ids": "; ".join(row["skill_evidence_row_ids"]),
            }
            for row in target_index.values()
        ],
    )
    readiness = {
        "source_sha256": sha,
        "source_ku_headings_verified": source_kus is not None,
        "source_ku_heading_count": len(source_kus) if source_kus is not None else None,
        "knowledge_areas": [
            {
                "id": ka["id"],
                "status": ka["inventory_status"],
                "expected_kus": ka["knowledge_unit_count"],
                "source_ku_heading_count": heading_counts[ka["id"]]
                if source_kus is not None
                else None,
                "source_ku_count_matches_overview": (
                    heading_counts[ka["id"]] == ka["knowledge_unit_count"]
                    if source_kus is not None
                    else None
                ),
                "collected_kus": sum(
                    r["ka_id"] == ka["id"] and r["kind"] == "knowledge_unit"
                    for r in target_index.values()
                ),
            }
            for ka in metadata["knowledge_areas"]
        ],
        "identifier_counts": dict(Counter(r["kind"] for r in target_index.values())),
        "relationship_counts": dict(Counter(r["target_status"] for r in relationships)),
        "open_source_review_items": sum(r["status"] == "open" for r in review_rows),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "mapping-readiness.json").write_text(
        json.dumps(readiness, indent=2) + "\n", encoding="utf-8"
    )
    write_csv(out / "identifier-index.csv", cols, index)
    write_csv(
        out / "knowledge-units.csv",
        cols
        + [
            "title",
            "allocated_cs_core",
            "gross_cs_core",
            "allocated_ka_core",
            "gross_ka_core",
            "cs_core_raw",
            "ka_core_raw",
        ],
        kus,
    )
    write_csv(
        out / "topics.csv",
        cols
        + [
            "ku_id",
            "number",
            "core",
            "skill_levels",
            "cs_core_skill_levels",
            "ka_core_skill_levels",
            "skill_coverage",
            "text",
            "cross_references",
        ],
        topics,
    )
    write_csv(
        out / "learning-outcomes.csv",
        cols + ["ku_id", "number", "core", "role", "text"],
        outcomes,
    )
    write_csv(
        out / "core-topic-rows.csv",
        [
            "ka_id",
            "row_id",
            "mapping_status",
            "ku_cell",
            "topic_cell",
            "skill_cell",
            "core_cell",
            "hours_cell",
            "linked_topic_ids",
            "source_line",
            "source_sha256",
            "inventory_status",
        ],
        ks,
    )
    write_csv(
        out / "relationships.csv",
        [
            "ka_id",
            "type",
            "from_id",
            "to_id",
            "from_qualified_id",
            "to_qualified_id",
            "target_kind",
            "core",
            "hours",
            "target_status",
            "source_line",
            "source_sha256",
            "inventory_status",
        ],
        relationships,
    )
    write_csv(
        out / "review-queue.csv",
        [
            "ka_id",
            "id",
            "severity",
            "status",
            "code",
            "target",
            "message",
            "source_line",
            "record_pointer",
            "body_text",
            "table_text",
            "source_sha256",
            "decision_id",
        ],
        review_rows,
    )
    counts = Counter(
        (r["ka_id"], r["code"], r["severity"], r["status"]) for r in review_rows
    )
    write_csv(
        out / "review-summary.csv",
        ["ka_id", "code", "severity", "status", "count"],
        [
            {"ka_id": k[0], "code": k[1], "severity": k[2], "status": k[3], "count": v}
            for k, v in sorted(counts.items())
        ],
    )
    print(
        f"Exported {len(kus)} KUs, {len(topics)} topics, {len(outcomes)} LO occurrences, {len(review_rows)} review items; {len(index)} version-qualified IDs"
    )


if __name__ == "__main__":
    main()
