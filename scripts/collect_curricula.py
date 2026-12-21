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

from parsers.cs2023 import parse_catalog, parse_ka, read_html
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
    for decision in entries:
        if not all(
            str(decision.get(field, "")).strip()
            for field in ("id", "reviewer", "date", "rationale", "source_locator")
        ):
            raise ValueError(
                "Each decision needs id, reviewer, date, rationale, and source_locator"
            )
        targets = decision.get("issue_ids", [])
        if not targets or any(
            target not in by_id or target in resolved for target in targets
        ):
            raise ValueError(
                f"Unknown or already resolved issue in decision {decision['id']}"
            )
        action = decision.get("action")
        patches = decision.get("patches", [])
        if action == "patch" and not patches:
            raise ValueError("Patch decision must provide at least one guarded patch")
        if action == "accept_source" and patches:
            raise ValueError("Accept-source decision cannot modify source-derived data")
        if action not in {"patch", "accept_source"}:
            raise ValueError(f"Unknown decision action {action!r}")
        for patch in patches:
            apply_patch(data, patch)
        for target in targets:
            by_id[target]["status"] = "resolved"
            by_id[target]["decision_id"] = decision["id"]
            resolved.add(target)
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--source", type=Path, help="Locally saved official report HTML"
    )
    source.add_argument(
        "--live", action="store_true", help="Download the official HTML"
    )
    parser.add_argument("--output", type=Path, default=ROOT / ".optional" / "cs2023-ai")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=["ai"],
        default=["ai"],
        help="M1/M2 currently validates AI only",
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
    data, issues = parse_ka(doc, "AI")
    data.update({"schema_version": "1.0.0", "source_sha256": sha})
    for item in issues:
        item["status"] = "open"
    decisions_file = args.decisions
    if decisions_file is None:
        decisions_file = (
            ROOT / "curricula" / "cs2023" / "knowledge-areas" / "ai" / "decisions.json"
        )
    decisions = (
        json.loads(decisions_file.read_text(encoding="utf-8-sig"))
        if decisions_file.exists()
        else {"decisions": []}
    )
    applied = apply_decisions(data, issues, decisions, sha)
    errors = semantic_errors(data, metadata)
    open_count = sum(item["status"] == "open" for item in issues)
    data["inventory_status"] = "reviewed" if not errors and not open_count else "draft"
    metadata["knowledge_areas"][0]["inventory_status"] = data["inventory_status"]
    base = args.output.resolve()
    if base == ROOT.resolve():
        raise ValueError("Use a staging output directory, not the repository root")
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
                    "status": data["inventory_status"],
                }
            ],
        },
    )
    write_json(base / "curricula" / "cs2023" / "metadata.json", metadata)
    write_json(base / "curricula" / "cs2023" / "sources.json", source_manifest)
    folder = base / "curricula" / "cs2023" / "knowledge-areas" / "ai"
    write_json(folder / "ai.json", data)
    review = {
        "source_sha256": sha,
        "inventory_status": data["inventory_status"],
        "open_count": open_count,
        "semantic_errors": errors,
        "issues": issues,
        "applied_decisions": applied,
    }
    write_json(folder / "review.json", review)
    print(
        f"AI KUs: {len(data['knowledge_units'])}; topics: {sum(len(u['topics']) for u in data['knowledge_units'])}; "
        f"outcomes: {sum(len(u['learning_outcomes']) for u in data['knowledge_units'])}; open review issues: {open_count}; semantic errors: {len(errors)}"
    )
    print(f"Status: {data['inventory_status']}; output: {base}")
    return 1 if errors or (args.require_reviewed and open_count) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, IndexError) as error:
        print(f"Collection failed: {error}", file=sys.stderr)
        sys.exit(2)
