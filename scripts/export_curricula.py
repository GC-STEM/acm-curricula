"""Export a version-aware, multi-KA mapping inventory and human review queue."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Json = dict[str, Any]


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
    args = parser.parse_args()
    edition = args.input / "curricula" / "cs2023"
    metadata = json.loads((edition / "metadata.json").read_text(encoding="utf-8-sig"))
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
    known = {record["id"] for record in index}
    for relation in relationships:
        relation["target_status"] = (
            "collected" if relation["to_id"] in known else "unresolved_or_not_collected"
        )
    write_csv(
        out / "relationships.csv",
        [
            "ka_id",
            "type",
            "from_id",
            "to_id",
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
