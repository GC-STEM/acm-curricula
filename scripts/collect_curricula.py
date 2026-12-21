"""Collect CS2023 into a reviewable, private staging directory."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from parsers.cs2023 import parse_catalog, parse_ka, read_html, skill_names
from validate_curricula import semantic_errors

Json = dict[str, Any]
ROOT = Path(__file__).resolve().parents[1]
URL = "https://csed.acm.org/wp-content/uploads/2025/11/CS2023-Report.htm"
DOI = "10.1145/3664191"


def write_json(path: Path, data: Json) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def resolve_pointer(root: Any, pointer: str) -> tuple[Any, str]:
    """Resolve a JSON Pointer (RFC 6901) to its parent and final component."""
    if not pointer.startswith("/"):
        raise ValueError("Patch path must be a non-root JSON Pointer")
    parts = [
        part.replace("~1", "/").replace("~0", "~") for part in pointer[1:].split("/")
    ]
    parent = root
    for part in parts[:-1]:
        parent = parent[int(part)] if isinstance(parent, list) else parent[part]
    return parent, parts[-1]


def apply_patch(root: Json, patch: Json) -> None:
    """Apply an explicit change with an optimistic expected-value guard."""
    parent, component = resolve_pointer(root, patch["path"])
    is_list = isinstance(parent, list)
    key: Any = int(component) if is_list and component != "-" else component
    if patch["op"] == "add":
        if is_list:
            if component != "-":
                raise ValueError("List additions must append using /-")
            parent.append(copy.deepcopy(patch["value"]))
        else:
            if key in parent:
                raise ValueError(f"Add target already exists: {patch['path']}")
            parent[key] = copy.deepcopy(patch["value"])
        return
    if parent[key] != patch["expected"]:
        raise ValueError(f"Expected value mismatch: {patch['path']}")
    if patch["op"] == "replace":
        parent[key] = copy.deepcopy(patch["value"])
    elif patch["op"] == "remove":
        del parent[key]
    else:
        raise ValueError(f"Unknown patch operation {patch['op']!r}")


def apply_table_alignments(data: Json, alignments: list[Json]) -> None:
    """Rebuild manually aligned source-row evidence from pinned paragraph locators."""
    topics = {
        topic["id"]: topic
        for unit in data["knowledge_units"]
        for topic in unit["topics"]
    }
    rows = {row["id"]: row for row in data["core_topic_rows"]}
    groups = {group["id"]: group for group in data["hour_groups"]}
    seen_rows: set[str] = set()
    affected_groups: set[str] = set()
    for alignment in alignments:
        row_id = alignment["row_id"]
        if row_id in seen_rows or row_id not in rows:
            raise ValueError(f"Unknown or repeated alignment row: {row_id}")
        seen_rows.add(row_id)
        row = rows[row_id]
        if len(row["cells"]) != 5:
            raise ValueError(f"Unexpected source cells: {row_id}")
        group = groups[row["hours_group_id"]]
        core = {"CS": "cs_core", "KA": "ka_core"}.get(row["cells"][3]["text"])
        if core is None or group["core"] != core:
            raise ValueError(
                f"Manual alignment requires an unambiguous core tier: {row_id}"
            )
        affected_groups.add(group["id"])
        topic_paragraphs = {
            p["line"]: p["text"] for p in row["cells"][1]["paragraphs"] if p["text"]
        }
        skill_paragraphs = {
            p["line"]: p["text"] for p in row["cells"][2]["paragraphs"] if p["text"]
        }
        for topic in topics.values():
            topic["skill_evidence"] = [
                e for e in topic["skill_evidence"] if e.get("row_id") != row_id
            ]
        row["linked_topic_ids"] = []
        covered: set[int] = set()
        seen_entries: set[tuple[str, tuple[int, ...]]] = set()
        for link in alignment["links"]:
            topic = topics.get(link["topic_id"])
            if (
                topic is None
                or topic["core"] != core
                or topic["id"].split(":", 1)[0] not in group["ku_ids"]
            ):
                raise ValueError(
                    f"Invalid manual topic/core association: {link['topic_id']}"
                )
            topic_lines = link["topic_lines"]
            skill_lines = link["skill_lines"]
            key = (topic["id"], tuple(topic_lines))
            if (
                not topic_lines
                or len(set(topic_lines)) != len(topic_lines)
                or len(set(skill_lines)) != len(skill_lines)
                or key in seen_entries
                or any(line not in topic_paragraphs for line in topic_lines)
                or any(line not in skill_paragraphs for line in skill_lines)
            ):
                raise ValueError(
                    f"Invalid or repeated source paragraph locator: {row_id}"
                )
            seen_entries.add(key)
            covered.update(topic_lines)
            skill_raw = " ".join(skill_paragraphs[line] for line in skill_lines)
            if any(not skill_names(skill_paragraphs[line]) for line in skill_lines):
                raise ValueError(
                    f"Selected source paragraph lacks a skill label: {row_id}"
                )
            evidence: Json = {
                "location": {
                    **row["location"],
                    "line": topic_lines[0],
                    "anchor": None,
                },
                "skill_levels": skill_names(skill_raw),
                "hours_group_id": group["id"],
                "table_text": " ".join(topic_paragraphs[line] for line in topic_lines),
                "scope": "table_row",
                "row_id": row_id,
                "table_core": core,
                "skill_raw": skill_raw,
                "topic_source_lines": topic_lines,
                "skill_source_lines": skill_lines,
            }
            topic["skill_evidence"].append(evidence)
            if topic["id"] not in row["linked_topic_ids"]:
                row["linked_topic_ids"].append(topic["id"])
        row["mapping_status"] = (
            "linked"
            if covered and covered == set(topic_paragraphs)
            else "partial"
            if covered
            else "unresolved"
        )
    for group_id in affected_groups:
        group = groups[group_id]
        group_rows = [rows[row_id] for row_id in group["row_ids"]]
        group["topic_ids"] = list(
            dict.fromkeys(t for row in group_rows for t in row["linked_topic_ids"])
        )
        group["mapping_status"] = (
            "linked"
            if all(row["mapping_status"] == "linked" for row in group_rows)
            else "partial"
            if group["topic_ids"]
            else "unresolved"
        )
    # Canonical levels are unions of retained source-row evidence only.
    # An ancestor's recommendation is contextual evidence, never inherited.
    for topic in topics.values():
        topic["skill_levels"] = sorted(
            {level for e in topic["skill_evidence"] for level in e["skill_levels"]}
        )
    for topic in topics.values():
        parent = topics.get(topic["parent_id"])
        while parent and not parent["skill_levels"]:
            parent = topics.get(parent["parent_id"])
        topic["skill_coverage"] = (
            "direct_table"
            if topic["skill_levels"]
            else "parent_table"
            if parent
            else "unmatched"
            if topic["core"] in {"cs_core", "ka_core"}
            else "not_applicable"
        )


def apply_decisions(
    data: Json, issues: list[Json], decisions: Json, source_hash: str
) -> list[Json]:
    """Bind manual decisions to the source bytes and specific detected issues."""
    entries = decisions.get("decisions", [])
    if entries and decisions.get("source_sha256") != source_hash:
        raise ValueError(
            "Decision source hash differs from the input source; review decisions again"
        )
    by_id = {item["id"]: item for item in issues}
    resolved: set[str] = set()
    decision_ids: set[str] = set()
    if len(by_id) != len(issues):
        raise ValueError("Review issue IDs must be unique")
    for decision in entries:
        if not all(
            str(decision.get(field, "")).strip()
            for field in ("id", "reviewer", "date", "rationale", "source_locator")
        ):
            raise ValueError(
                "Each decision needs id, reviewer, date, rationale, and source_locator"
            )
        if decision["id"] in decision_ids:
            raise ValueError(f"Duplicate decision ID: {decision['id']}")
        decision_ids.add(decision["id"])
        targets = decision.get("issue_ids", [])
        if not targets or any(
            target not in by_id or target in resolved for target in targets
        ):
            raise ValueError(
                f"Unknown or already resolved issue in decision {decision['id']}"
            )
        action = decision.get("action")
        patches = decision.get("patches", [])
        alignments = decision.get("alignments", [])
        if action == "patch" and not patches:
            raise ValueError("Patch decision must provide at least one guarded patch")
        if action == "accept_source" and patches:
            raise ValueError("Accept-source decision cannot modify source-derived data")
        if action == "align_table" and (patches or not alignments):
            raise ValueError(
                "Table-alignment decision needs source locators and no patches"
            )
        if action != "align_table" and alignments:
            raise ValueError("Only a table-alignment decision may specify alignments")
        if action not in {"patch", "accept_source", "align_table"}:
            raise ValueError(f"Unknown decision action {action!r}")
        if action == "align_table":
            apply_table_alignments(data, alignments)
        for patch in patches:
            apply_patch(data, patch)
        for target in targets:
            by_id[target]["status"] = "resolved"
            by_id[target]["decision_id"] = decision["id"]
            resolved.add(target)
    return entries


def summarize(ka: str, data: Json, review: Json) -> Json:
    return {
        "ka": ka.upper(),
        "knowledge_units": len(data["knowledge_units"]),
        "topics": sum(len(u["topics"]) for u in data["knowledge_units"]),
        "outcome_occurrences": sum(
            len(u["learning_outcomes"]) for u in data["knowledge_units"]
        ),
        "outcome_leaves": sum(
            r.get("role", "outcome") == "outcome"
            for u in data["knowledge_units"]
            for r in u["learning_outcomes"]
        ),
        "core_topic_rows": len(data.get("core_topic_rows", [])),
        "open_review_items": review["open_count"],
        "semantic_errors": len(review["semantic_errors"]),
        "status": data["inventory_status"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--source", type=Path, help="Locally saved official report HTML"
    )
    source.add_argument(
        "--live", action="store_true", help="Download the official HTML"
    )
    parser.add_argument("--output", type=Path, default=ROOT / ".optional" / "cs2023")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=["ai", "al", "msf", "sep", "se"],
        default=["ai", "al", "msf", "sep", "se"],
        help="Target Knowledge Areas (five verified M3 KAs)",
    )
    parser.add_argument(
        "--decisions",
        type=Path,
        help="Reviewed decision ledger JSON; never overwritten",
    )
    parser.add_argument(
        "--source-date", help="Optional known acquisition date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--require-reviewed",
        action="store_true",
        help="Exit nonzero if any review item remains",
    )
    args = parser.parse_args()
    if args.decisions and len(args.only) != 1:
        parser.error(
            "--decisions is allowed only for a single KA; use per-KA ledgers otherwise"
        )
    if len(set(args.only)) != len(args.only):
        parser.error("Duplicate KAs in --only")
    if args.live:
        with urlopen(
            Request(URL, headers={"User-Agent": "GC-STEM-Curricula-Collector/1.0"}),
            timeout=60,
        ) as response:
            raw = response.read()
        acquisition = "live_download"
        source_name = "CS2023-Report.htm"
    else:
        raw = args.source.read_bytes()
        acquisition = "local_file"
        source_name = args.source.name
    sha = hashlib.sha256(raw).hexdigest()
    processed = datetime.now(UTC).isoformat()
    doc = read_html(raw)
    metadata = parse_catalog(doc)
    metadata.update(
        {
            "title": "Computer Science Curricula 2023",
            "edition": "CS2023",
            "doi": DOI,
            "publishers": ["ACM", "IEEE Computer Society", "AAAI"],
            "sources_path": "sources.json",
        }
    )
    base = args.output.resolve()
    if base == ROOT.resolve():
        raise ValueError("Use a staging output directory, not the repository root")
    # Incremental runs retain previously collected KAs only when source identity matches.
    previous_meta = base / "curricula" / "cs2023" / "metadata.json"
    previous_sources = base / "curricula" / "cs2023" / "sources.json"
    preserved: list[Json] = []
    if previous_meta.exists() or previous_sources.exists():
        if not (previous_meta.exists() and previous_sources.exists()):
            raise ValueError(
                "Incomplete existing snapshot; choose a new output directory"
            )
        prior_source = json.loads(previous_sources.read_text(encoding="utf-8-sig"))
        if prior_source["sources"][0]["sha256"] != sha:
            raise ValueError(
                "Output already contains another source fingerprint; select a new snapshot directory"
            )
        prior_meta = json.loads(previous_meta.read_text(encoding="utf-8-sig"))
        for previous in prior_meta["knowledge_areas"]:
            old_ka = previous["id"].lower()
            if old_ka in args.only or previous["inventory_status"] == "not_collected":
                continue
            old_folder = base / "curricula" / "cs2023" / "knowledge-areas" / old_ka
            old_data = json.loads(
                (old_folder / f"{old_ka}.json").read_text(encoding="utf-8-sig")
            )
            old_review = json.loads(
                (old_folder / "review.json").read_text(encoding="utf-8-sig")
            )
            if old_data["source_sha256"] != sha or old_review["source_sha256"] != sha:
                raise ValueError(
                    f"Prior KA {old_ka} has a different source fingerprint"
                )
            entry = next(
                row
                for row in metadata["knowledge_areas"]
                if row["id"] == previous["id"]
            )
            entry["inventory_status"] = previous["inventory_status"]
            preserved.append(summarize(old_ka, old_data, old_review))
    result_rows: list[Json] = preserved
    for ka in args.only:
        data, issues = parse_ka(doc, ka.upper())
        data.update({"schema_version": "1.1.0", "source_sha256": sha})
        for item in issues:
            item["status"] = "open"
        decisions_file = (
            args.decisions
            or ROOT / "curricula" / "cs2023" / "knowledge-areas" / ka / "decisions.json"
        )
        decisions = (
            json.loads(decisions_file.read_text(encoding="utf-8-sig"))
            if decisions_file.exists()
            else {"decisions": []}
        )
        applied = apply_decisions(data, issues, decisions, sha)
        errors = semantic_errors(data, metadata)
        open_count = sum(item["status"] == "open" for item in issues)
        data["inventory_status"] = (
            "reviewed" if not errors and not open_count else "draft"
        )
        entry = next(
            row for row in metadata["knowledge_areas"] if row["id"] == ka.upper()
        )
        entry["inventory_status"] = data["inventory_status"]
        folder = base / "curricula" / "cs2023" / "knowledge-areas" / ka
        write_json(folder / f"{ka}.json", data)
        review = {
            "source_sha256": sha,
            "inventory_status": data["inventory_status"],
            "open_count": open_count,
            "semantic_errors": errors,
            "issues": issues,
            "applied_decisions": applied,
        }
        write_json(folder / "review.json", review)
        summary = summarize(ka, data, review)
        result_rows.append(summary)
        print(
            f"{summary['ka']}: {summary['knowledge_units']} KUs, {summary['topics']} topics, {summary['outcome_occurrences']} LO occurrences, {open_count} open review items; {len(errors)} semantic errors"
        )
    write_json(
        base / "collection-summary.json",
        {"source_sha256": sha, "knowledge_areas": result_rows},
    )
    aggregate_status = (
        "reviewed"
        if result_rows and all(row["status"] == "reviewed" for row in result_rows)
        else "draft"
    )
    source_manifest = {
        "curriculum_id": "cs2023",
        "sources": [
            {
                "id": "cs2023-html",
                "url": URL,
                "format": "text/html",
                "filename": source_name,
                "acquisition": acquisition,
                "acquired_date": args.source_date,
                "processed_at": processed,
                "sha256": sha,
                "size_bytes": len(raw),
            },
            {
                "id": "cs2023-publication",
                "url": f"https://doi.org/{DOI}",
                "format": "publication",
            },
        ],
    }
    write_json(
        base / "catalog" / "catalog.json",
        {
            "schema_version": "1.0.0",
            "curricula": [
                {
                    "id": "cs2023",
                    "title": metadata["title"],
                    "metadata_path": "curricula/cs2023/metadata.json",
                    "status": aggregate_status,
                }
            ],
        },
    )
    write_json(base / "curricula" / "cs2023" / "metadata.json", metadata)
    write_json(base / "curricula" / "cs2023" / "sources.json", source_manifest)
    print(f"Status: {aggregate_status}; output: {base}")
    return int(
        any(
            row["semantic_errors"]
            or (args.require_reviewed and row["open_review_items"])
            for row in result_rows
        )
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, IndexError) as error:
        print(f"Collection failed: {error}", file=sys.stderr)
        sys.exit(2)
