"""Export mapping-oriented CSVs and a human-review queue from a staged inventory."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Json = dict[str, Any]


def write_csv(path: Path, columns: list[str], rows: list[Json]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / ".optional" / "cs2023-ai")
    parser.add_argument(
        "--output", type=Path, help="Default: exports directory within staging"
    )
    args = parser.parse_args()
    folder = args.input / "curricula" / "cs2023" / "knowledge-areas" / "ai"
    data = json.loads((folder / "ai.json").read_text(encoding="utf-8"))
    review = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    out = args.output or args.input / "exports"
    topics: list[Json] = []
    outcomes: list[Json] = []
    by_id: dict[str, tuple[str, Json]] = {}
    for unit_index, unit in enumerate(data["knowledge_units"]):
        by_id[unit["id"]] = (f"/knowledge_units/{unit_index}", unit)
        for topic_index, topic in enumerate(unit["topics"]):
            pointer = f"/knowledge_units/{unit_index}/topics/{topic_index}"
            by_id[topic["id"]] = (pointer, topic)
            topics.append(
                {
                    **topic,
                    "qualified_id": f"cs2023:{topic['id']}",
                    "ku_id": unit["id"],
                    "skill_levels": "; ".join(topic["skill_levels"]),
                    "source_line": topic["location"]["line"],
                    "cross_references": "; ".join(topic["cross_references"]),
                    "inventory_status": data["inventory_status"],
                }
            )
        for outcome_index, outcome in enumerate(unit["learning_outcomes"]):
            by_id[outcome["id"]] = (
                f"/knowledge_units/{unit_index}/learning_outcomes/{outcome_index}",
                outcome,
            )
            outcomes.append(
                {
                    **outcome,
                    "qualified_id": f"cs2023:{outcome['id']}",
                    "ku_id": unit["id"],
                    "source_line": outcome["location"]["line"],
                    "inventory_status": data["inventory_status"],
                }
            )
    write_csv(
        out / "topics.csv",
        [
            "qualified_id",
            "id",
            "ku_id",
            "number",
            "parent_id",
            "core",
            "skill_levels",
            "text",
            "cross_references",
            "source_line",
            "inventory_status",
        ],
        topics,
    )
    write_csv(
        out / "learning-outcomes.csv",
        [
            "qualified_id",
            "id",
            "ku_id",
            "number",
            "core",
            "text",
            "source_line",
            "inventory_status",
        ],
        outcomes,
    )
    rows: list[Json] = []
    for item in review["issues"]:
        pointer, record = by_id.get(item["target"], ("", {}))
        rows.append(
            {
                **item,
                "source_line": item["location"]["line"],
                "record_pointer": pointer,
                "body_text": record.get("text", ""),
                "table_text": " | ".join(
                    e["table_text"] for e in record.get("skill_evidence", [])
                ),
                "source_sha256": review["source_sha256"],
            }
        )
    write_csv(
        out / "review-queue.csv",
        [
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
        rows,
    )
    print(
        f"Exported {len(topics)} topics, {len(outcomes)} outcomes, {len(rows)} review items to {out}"
    )


if __name__ == "__main__":
    main()
