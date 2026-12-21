"""Parse the CS2023 Word-HTML knowledge model and core-topic tables."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

Json = dict[str, Any]
ID = re.compile(r"^([A-Z]+-[A-Za-z][A-Za-z0-9/-]*)(?::\s*(.+))?$")
REF = re.compile(r"\b[A-Z]{2,4}-[A-Za-z][A-Za-z0-9/-]*\b")
EXPLICIT_REF = re.compile(
    r"\b(?:see also|cross[- ]reference)\s*:\s*([^)]*)", re.IGNORECASE
)
MARK = re.compile(r"^([0-9]+|[A-Za-z]+)[.)]\s*(.*)$")
LEVEL = re.compile(r"\bmso-list:[^;]*?\blevel(\d+)\b", re.IGNORECASE)
SKILLS = ("Explain", "Apply", "Evaluate", "Develop")


def clean(text: str) -> str:
    return " ".join(text.replace("\u00ad", "").split())


@dataclass
class Block:
    tag: str
    line: int
    attrs: dict[str, str]
    pieces: list[str] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return clean("".join(self.pieces))


@dataclass
class Cell:
    line: int
    attrs: dict[str, str]
    blocks: list[Block] = field(default_factory=list)
    pieces: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return clean(" ".join(b.text for b in self.blocks)) or clean(
            "".join(self.pieces)
        )


@dataclass
class Table:
    line: int
    attrs: dict[str, str]
    rows: list[list[Cell]] = field(default_factory=list)


class WordHTML(HTMLParser):
    """Read semantic blocks and table cells without requiring Word or a DOM library."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.tables: list[Table] = []
        self.block: Block | None = None
        self.table: Table | None = None
        self.row: list[Cell] | None = None
        self.cell: Cell | None = None
        self.in_body = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {key: value or "" for key, value in attrs}
        line = self.getpos()[0]
        if tag == "body":
            self.in_body = True
        if not self.in_body:
            return
        if tag == "table":
            self.table = Table(line, a)
            self.tables.append(self.table)
        elif tag == "tr" and self.table is not None:
            self.row = []
            self.table.rows.append(self.row)
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = Cell(line, a)
            self.row.append(self.cell)
        elif tag in {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li"}:
            self.block = Block(tag, line, a)
            if self.cell is not None:
                self.cell.blocks.append(self.block)
            elif self.table is None:
                self.blocks.append(self.block)
        elif tag == "a" and self.block is not None:
            if anchor := a.get("name") or a.get("id"):
                self.block.anchors.append(anchor)
            if href := a.get("href"):
                self.block.links.append(href)
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag: str) -> None:
        if self.block is not None and tag == self.block.tag:
            self.block = None
        if tag in {"td", "th"}:
            self.cell = None
        elif tag == "tr":
            self.row = None
        elif tag == "table":
            self.table = None
        elif tag == "body":
            self.in_body = False

    def handle_data(self, data: str) -> None:
        if self.block is not None:
            self.block.pieces.append(data)
        elif self.cell is not None:
            self.cell.pieces.append(data)


def read_html(raw: bytes) -> WordHTML:
    """Respect the report's declared encoding, including Windows-1252."""
    match = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", raw[:8192], re.IGNORECASE)
    encoding = match.group(1).decode("ascii") if match else "utf-8-sig"
    if raw.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    doc = WordHTML()
    doc.feed(raw.decode(encoding))
    doc.close()
    return doc


def location(line: int, anchor: str | None = None) -> Json:
    return {"source_id": "cs2023-html", "line": line, "anchor": anchor}


def classification(text: str) -> str | None:
    value = re.sub(
        r"[\s-]+", "", text.split(":", 1)[0].strip(), flags=re.IGNORECASE
    ).lower()
    return {"cscore": "cs_core", "kacore": "ka_core", "noncore": "non_core"}.get(value)


def marker(block: Block) -> tuple[int, str, str] | None:
    match = MARK.match(block.text)
    level_match = LEVEL.search(block.attrs.get("style", ""))
    if not match:
        return None
    label, content = match.groups()
    if level_match:
        level = int(level_match.group(1))
    elif label.isdecimal():
        level = 1
    else:
        return None
    # Word can reset numbering-list level independently of visible indentation.
    indent = re.search(r"margin-left:\s*([0-9.]+)in", block.attrs.get("style", ""))
    if indent and label.isdecimal() and float(indent.group(1)) == 0.25:
        level = 1
    elif indent and label.isalpha() and level == 1 and float(indent.group(1)) == 0.5:
        level = 2
    return level, label.lower(), content


def expand_rows(table: Table) -> list[list[Cell]]:
    """Expand merged cells by reference, not by copying their hour values."""
    pending: dict[int, tuple[int, Cell]] = {}
    result: list[list[Cell]] = []
    for raw_row in table.rows:
        current: dict[int, Cell] = {col: cell for col, (_, cell) in pending.items()}
        pending = {
            col: (remaining - 1, cell)
            for col, (remaining, cell) in pending.items()
            if remaining > 1
        }
        col = 0
        for cell in raw_row:
            while col in current:
                col += 1
            colspan = int(cell.attrs.get("colspan", "1"))
            rowspan = int(cell.attrs.get("rowspan", "1"))
            for offset in range(colspan):
                if col + offset in current:
                    raise ValueError(f"Overlapping table cells at line {cell.line}")
                current[col + offset] = cell
                if rowspan > 1:
                    pending[col + offset] = (rowspan - 1, cell)
            col += colspan
        result.append([current[index] for index in sorted(current)])
    return result


def issue(
    code: str, target: str, message: str, line: int, *, severity: str = "error"
) -> Json:
    return {
        "id": f"{code}:{target}:{line}",
        "code": code,
        "target": target,
        "severity": severity,
        "message": message,
        "location": location(line),
    }


def parse_unit(
    heading: Block,
    blocks: list[Block],
    issues: list[Json],
    *,
    known_kus: set[str] | None = None,
) -> Json:
    match = ID.fullmatch(heading.text)
    assert match is not None
    ku, title = match.groups()
    known = known_kus if known_kus is not None else {ku}
    # A heading containing only the publisher KU code (MSF-Calculus) has no title.
    title = title or ku.split("-", 1)[1]
    anchor = heading.anchors[0] if heading.anchors else None
    unit: Json = {
        "id": ku,
        "title": title,
        "location": location(heading.line, anchor),
        "topics": [],
        "learning_outcomes": [],
        "notes": [],
        "source_heading": heading.text,
        "anchors": heading.anchors,
    }
    mode = "topic"
    core: str | None = None
    outcome_core: str | None = None
    stack: list[str] = []
    seen: set[str] = set()
    for block in blocks:
        text = block.text
        if not text:
            continue
        if re.match(r"^Illustrative Learning Outcomes\b", text, re.IGNORECASE):
            mode = "outcome"
            stack.clear()
            continue
        if kind := classification(text):
            if ":" in text and text.partition(":")[2].strip():
                unit["notes"].append(
                    {
                        "text": text,
                        "location": location(block.line),
                        "section": mode,
                        "core": kind,
                    }
                )
            if mode == "topic":
                core = kind
            else:
                outcome_core = kind
            stack.clear()
            continue
        parsed = marker(block)
        if parsed is None:
            unit["notes"].append(
                {
                    "text": text,
                    "location": location(block.line),
                    "section": mode,
                    "core": core if mode == "topic" else outcome_core,
                }
            )
            if LEVEL.search(block.attrs.get("style", "")):
                issues.append(
                    issue(
                        "unparsed-list-item",
                        ku,
                        "List marker could not be decoded; inspect the source line.",
                        block.line,
                    )
                )
            elif (
                not re.match(r"^\(?(Note\b|See also:)", text, re.IGNORECASE)
                and not text.startswith("The recommended topics are the same between")
                and (core is not None or mode == "outcome")
            ):
                issues.append(
                    issue(
                        "unclassified-paragraph",
                        ku,
                        "Paragraph inside a KU is not a numbered topic/outcome; review its role.",
                        block.line,
                        severity="warning",
                    )
                )
            continue
        level, label, content = parsed
        if level > len(stack) + 1:
            issues.append(
                issue(
                    "hierarchy-gap",
                    ku,
                    f"List depth {level} has no immediate parent.",
                    block.line,
                )
            )
        stack = stack[: level - 1] + [label]
        number = ".".join(stack)
        item_id = f"{ku}:{number}" if mode == "topic" else f"{ku}:LO:{number}"
        if item_id in seen:
            issues.append(
                issue(
                    "duplicate-number",
                    item_id,
                    "Source numbering repeats; resolve without silently renumbering.",
                    block.line,
                )
            )
            # Retain every occurrence for manual review rather than overwrite one.
        seen.add(item_id)
        record: Json = {
            "id": item_id,
            "number": number,
            "text": content,
            "location": location(block.line),
        }
        if mode == "topic":
            # A hyphenated token is a cross-reference only when it matches a
            # KU heading in the endorsed report, including uncollected KAs.
            references = sorted((set(REF.findall(content)) & known) - {ku})
            explicit = {
                ref
                for annotated in EXPLICIT_REF.findall(content)
                for ref in REF.findall(annotated)
            }
            for unresolved in sorted(explicit - known):
                issues.append(
                    issue(
                        "unrecognized-cross-reference",
                        item_id,
                        f"Explicit source reference {unresolved!r} has no matching KU heading; preserve the source text.",
                        block.line,
                        severity="warning",
                    )
                )
            record.update(
                {
                    "core": core,
                    "parent_id": f"{ku}:{'.'.join(stack[:-1])}"
                    if len(stack) > 1
                    else None,
                    "skill_levels": [],
                    "skill_evidence": [],
                    "cross_references": references,
                }
            )
            if core is None:
                issues.append(
                    issue(
                        "missing-core",
                        item_id,
                        "No preceding core classification.",
                        block.line,
                    )
                )
            unit["topics"].append(record)
        else:
            record["core"] = outcome_core
            record["parent_id"] = (
                f"{ku}:LO:{'.'.join(stack[:-1])}" if len(stack) > 1 else None
            )
            unit["learning_outcomes"].append(record)
    outcome_parents = {
        r["parent_id"] for r in unit["learning_outcomes"] if r["parent_id"]
    }
    for r in unit["learning_outcomes"]:
        r["role"] = "group" if r["id"] in outcome_parents else "outcome"
    return unit


def parse_ka(doc: WordHTML, ka: str) -> tuple[Json, list[Json]]:
    issues: list[Json] = []
    units: list[Json] = []
    known_kus = {
        match.group(1)
        for heading in doc.blocks
        if heading.tag == "h3" and (match := ID.fullmatch(heading.text))
    }
    for index, heading in enumerate(doc.blocks):
        if (
            heading.tag != "h3"
            or not (match := ID.fullmatch(heading.text))
            or not match.group(1).startswith(f"{ka}-")
        ):
            continue
        end = index + 1
        while end < len(doc.blocks) and doc.blocks[end].tag not in {"h1", "h2", "h3"}:
            end += 1
        units.append(
            parse_unit(
                heading, doc.blocks[index + 1 : end], issues, known_kus=known_kus
            )
        )
    result: Json = {
        "curriculum_id": "cs2023",
        "id": ka,
        "title": "Artificial Intelligence" if ka == "AI" else ka,
        "knowledge_units": units,
        "hour_groups": [],
        "core_hours": {},
        "dispositions": [],
        "relationships": [],
        "core_topic_rows": [],
        "unmatched_hour_summary_rows": [],
        "disposition_notes": [],
    }
    if not units:
        issues.append(issue("missing-ka", ka, "No knowledge unit headings found.", 1))
        return result, issues
    prior_headings = [
        b for b in doc.blocks if b.tag == "h1" and b.line < units[0]["location"]["line"]
    ]
    if prior_headings:
        heading = prior_headings[-1]
        result["title"] = re.sub(r"\s*\([A-Z]+\)\s*$", "", heading.text)
        result["location"] = location(
            heading.line, heading.anchors[0] if heading.anchors else None
        )
    populate_dispositions(doc, result, issues)
    populate_core_hours(doc, result, issues)
    populate_skill_table(doc, result, issues)
    reconcile_hour_tables(result, issues)
    return result, issues


def populate_core_hours(doc: WordHTML, result: Json, issues: list[Json]) -> None:
    ka = result["id"]
    first_line = result["knowledge_units"][0]["location"]["line"]
    # The KA overview's hour summary is immediately before its first KU.
    candidates = [
        table
        for table in doc.tables
        if table.line < first_line
        and table.rows
        and "knowledge unit" in " ".join(c.text.lower() for c in table.rows[0])
        and "cs core" in " ".join(c.text.lower() for c in table.rows[0])
        and "ka core" in " ".join(c.text.lower() for c in table.rows[0])
    ]
    if not candidates:
        issues.append(
            issue(
                "missing-hour-summary",
                ka,
                "No KA hour summary table found.",
                first_line,
            )
        )
        return
    table = candidates[-1]
    units = {
        clean(unit["title"]).casefold(): unit for unit in result["knowledge_units"]
    }
    anchors = {
        anchor: unit for unit in result["knowledge_units"] for anchor in unit["anchors"]
    }
    for row in expand_rows(table)[1:]:
        if len(row) < 3:
            continue
        name, cs, kc = (cell.text for cell in row[:3])
        if name.casefold().startswith("total"):
            result["core_hours"] = hour_summary(cs, kc, row[0].line)
            continue
        linked = {
            anchors[link[1:]]["id"]: anchors[link[1:]]
            for block in row[0].blocks
            for link in block.links
            if link.startswith("#") and link[1:] in anchors
        }
        unit = (
            next(iter(linked.values()))
            if len(linked) == 1
            else units.get(name.casefold())
        )
        if unit is not None and name.casefold() != unit["title"].casefold():
            issues.append(
                issue(
                    "hour-title-variant",
                    unit["id"],
                    "Hour-summary title differs from the KU heading; linked using the explicit source anchor.",
                    row[0].line,
                    severity="warning",
                )
            )
        if unit is None:
            result["unmatched_hour_summary_rows"].append(
                {"title": name, "hours": hour_summary(cs, kc, row[0].line)}
            )
            issues.append(
                issue(
                    "unmatched-hour-row",
                    ka,
                    f"No exact KU title match for {name!r}.",
                    row[0].line,
                )
            )
            continue
        unit["core_hours"] = hour_summary(cs, kc, row[0].line)
        unit["core_hours"]["source_title"] = name


def cell_record(cell: Cell) -> Json:
    return {
        "line": cell.line,
        "text": cell.text,
        "paragraphs": [{"line": b.line, "text": b.text} for b in cell.blocks],
    }


def compact_marker(text: str) -> tuple[str, str] | None:
    match = re.match(
        r"^(\d+)([a-z])(?:\s+([ivxlcdm]+))?[.)]\s*(.+)$", text, re.IGNORECASE
    )
    if not match:
        return None
    decimal, alpha, roman, content = match.groups()
    return ".".join(x.lower() for x in (decimal, alpha, roman) if x), content


def skill_names(text: str) -> list[str]:
    """Extract publisher skill labels in the standard evidence order."""
    return [name for name in SKILLS if re.search(rf"\b{name}\b", text, re.IGNORECASE)]


def mixed_skill_levels(text: str) -> tuple[dict[str, list[str]], bool]:
    """Preserve CS/KA recommendations independently, never merging labeled tiers."""
    labels = list(re.finditer(r"\b(CS|KA)[-\s]+Core\s*:\s*", text, re.IGNORECASE))
    if not labels:
        shared = skill_names(text)
        return {"cs_core": shared, "ka_core": shared.copy()}, bool(shared)
    tier_values: dict[str, list[str]] = {"cs_core": [], "ka_core": []}
    counts = {"cs_core": 0, "ka_core": 0}
    for index, match in enumerate(labels):
        key = f"{match.group(1).lower()}_core"
        counts[key] += 1
        end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
        tier_values[key] = (
            skill_names(text[match.end() : end]) if counts[key] == 1 else []
        )
    complete = all(counts[key] == 1 and tier_values[key] for key in counts)
    return tier_values, complete


def populate_skill_table(doc: WordHTML, result: Json, issues: list[Json]) -> None:
    ka = result["id"]
    title = result["title"]
    candidates = [
        table
        for table in doc.tables
        if clean(table.attrs.get("title", "")).casefold()
        == f"core hour table for {title}".casefold()
    ]
    if len(candidates) != 1:
        issues.append(
            issue(
                "missing-skill-table",
                ka,
                f"Expected exactly one skill table; found {len(candidates)}.",
                1,
            )
        )
        return
    table = candidates[0]
    units = {unit["id"]: unit for unit in result["knowledge_units"]}
    groups: dict[int, Json] = {}
    for row in expand_rows(table)[1:]:
        rowline = row[1].line if len(row) >= 2 else row[0].line
        raw_row: Json = {
            "id": f"{ka}:row:{rowline}",
            "location": location(rowline),
            "cells": [cell_record(c) for c in row],
            "linked_topic_ids": [],
            "mapping_status": "unresolved",
        }
        result["core_topic_rows"].append(raw_row)
        if len(row) != 5:
            issues.append(
                issue(
                    "unexpected-skill-row",
                    ka,
                    f"Expected five columns, found {len(row)}.",
                    rowline,
                )
            )
            continue
        ku_cell, topic_cell, skill_cell, core_cell, hour_cell = row
        refs = REF.findall(ku_cell.text)
        ku_ids = sorted({ref for ref in refs if ref in units})
        core = {"CS": "cs_core", "KA": "ka_core", "CS/KA": "cs_ka_core"}.get(
            core_cell.text.upper()
        )
        skills = skill_names(skill_cell.text)
        tiers: dict[str, list[str]] | None = None
        if core == "cs_ka_core":
            tiers, complete = mixed_skill_levels(skill_cell.text)
            if not complete:
                issues.append(
                    issue(
                        "ambiguous-tier-skill-row",
                        raw_row["id"],
                        "Mixed CS/KA row has incomplete or repeated skill-tier labels; retain raw evidence.",
                        rowline,
                    )
                )
        group = groups.setdefault(
            hour_cell.line,
            {
                "id": f"{ka}:hours:{hour_cell.line}",
                "ku_ids": [],
                "shared_with": [],
                "core": core,
                "hours_raw": hour_cell.text,
                "hour_components": [
                    float(b.text)
                    for b in hour_cell.blocks
                    if re.fullmatch(r"\d+(?:\.\d+)?", b.text)
                ],
                "hours": float(hour_cell.text)
                if re.fullmatch(r"\d+(?:\.\d+)?", hour_cell.text)
                else None,
                "topic_ids": [],
                "location": location(hour_cell.line),
                "row_ids": [],
                "mapping_status": "unresolved",
            },
        )
        group["ku_ids"] = sorted(set(group["ku_ids"]) | set(ku_ids))
        group["shared_with"] = sorted(
            set(group["shared_with"]) | (set(refs) - set(ku_ids))
        )
        group["row_ids"].append(raw_row["id"])
        raw_row["hours_group_id"] = group["id"]
        # Multiple in-KA codes or compact mixed entries do not establish an unambiguous KU-to-topic mapping.
        if len(ku_ids) != 1 or (ka == "AL" and len(refs) != 1):
            issues.append(
                issue(
                    "compound-skill-row",
                    raw_row["id"],
                    "Several KU entries share a detailed table row; retain the raw cells for manual alignment.",
                    rowline,
                )
            )
            continue
        ku = ku_ids[0]
        unit = units[ku]
        if not core or not skills:
            issues.append(
                issue(
                    "ambiguous-skill-row",
                    ku,
                    f"Core={core_cell.text!r}, skills={skill_cell.text!r}.",
                    topic_cell.line,
                )
            )
        stack: list[str] = []
        by_number: dict[str, list[Json]] = {}
        for topic in unit["topics"]:
            by_number.setdefault(topic["number"], []).append(topic)
        mapped = 0
        count = 0
        for block in topic_cell.blocks:
            if not block.text:
                continue
            count += 1
            item = marker(block)
            compact = compact_marker(block.text)
            if compact:
                number, content = compact
            elif item:
                level, label, content = item
                stack = stack[: level - 1] + [label]
                number = ".".join(stack)
            else:
                issues.append(
                    issue(
                        "unparsed-skill-topic",
                        ku,
                        "Numbered topic in skill table could not be decoded.",
                        block.line,
                    )
                )
                continue
            possible = by_number.get(number, [])
            if len(possible) != 1:
                issues.append(
                    issue(
                        "skill-topic-unmatched",
                        f"{ku}:{number}",
                        "Skill table topic number does not match exactly one body topic.",
                        block.line,
                    )
                )
                continue
            topic = possible[0]
            if topic["core"] != core and not (
                core == "cs_ka_core" and topic["core"] in {"cs_core", "ka_core"}
            ):
                issues.append(
                    issue(
                        "core-conflict",
                        topic["id"],
                        "Body and skill table core designations differ.",
                        block.line,
                    )
                )
                continue
            if clean(content).casefold() != clean(topic["text"]).casefold():
                issues.append(
                    issue(
                        "topic-wording-difference",
                        topic["id"],
                        "Body and core-table topic wording differ; verify correspondence.",
                        block.line,
                        severity="warning",
                    )
                )
            matched_skills = tiers[topic["core"]] if tiers is not None else skills
            topic["skill_levels"] = sorted(
                set(topic["skill_levels"]) | set(matched_skills)
            )
            evidence: Json = {
                "location": location(block.line),
                "skill_levels": matched_skills,
                "hours_group_id": group["id"],
                "table_text": content,
                "scope": "table_row",
                "row_id": raw_row["id"],
                "table_core": core,
                "skill_raw": skill_cell.text,
            }
            if tiers is not None:
                evidence["skill_levels_by_core"] = tiers
                by_core = topic.setdefault(
                    "skill_levels_by_core", {"cs_core": [], "ka_core": []}
                )
                for designation, levels in tiers.items():
                    by_core[designation] = sorted(
                        set(by_core[designation]) | set(levels)
                    )
            topic["skill_evidence"].append(evidence)
            if topic["id"] not in group["topic_ids"]:
                group["topic_ids"].append(topic["id"])
            if topic["id"] not in raw_row["linked_topic_ids"]:
                raw_row["linked_topic_ids"].append(topic["id"])
            mapped += 1
        raw_row["mapping_status"] = (
            "linked"
            if count and mapped == count
            else "partial"
            if mapped
            else "unresolved"
        )
    result["hour_groups"] = list(groups.values())
    for group in groups.values():
        statuses = [
            row["mapping_status"]
            for row in result["core_topic_rows"]
            if row["id"] in group["row_ids"]
        ]
        group["mapping_status"] = (
            "linked"
            if statuses and all(s == "linked" for s in statuses)
            else "partial"
            if group["topic_ids"]
            else "unresolved"
        )
        if group["hours"] is None:
            issues.append(
                issue(
                    "non-scalar-hour-cell",
                    group["id"],
                    "Detailed table hour value is not a single number; preserve raw value and do not sum it.",
                    group["location"]["line"],
                    severity="warning",
                )
            )
    for unit in units.values():
        hours = unit.get("core_hours", {})
        for hour_field, designation in (
            ("shared_cs_core", "cs_core"),
            ("shared_ka_core", "ka_core"),
        ):
            for shared in hours.get(hour_field, []):
                result["relationships"].append(
                    {
                        "type": "shared_core_hours",
                        "from_id": unit["id"],
                        "to_id": shared["ka_id"],
                        "hours": shared["hours"],
                        "core": designation,
                        "location": hours["location"],
                    }
                )
        topic_by_id = {topic["id"]: topic for topic in unit["topics"]}
        for topic in unit["topics"]:
            parent = topic_by_id.get(topic["parent_id"])
            inherited = False
            while parent:
                if parent["skill_levels"]:
                    inherited = True
                    break
                parent = topic_by_id.get(parent["parent_id"])
            topic["skill_coverage"] = (
                "direct_table"
                if topic["skill_levels"]
                else "parent_table"
                if inherited
                else "unmatched"
                if topic["core"] in {"cs_core", "ka_core"}
                else "not_applicable"
            )
            if (
                topic["core"] in {"cs_core", "ka_core"}
                and not topic["skill_levels"]
                and not inherited
            ):
                issues.append(
                    issue(
                        "missing-skill",
                        topic["id"],
                        "Core topic has no explicit skill-level value from the matched table row.",
                        topic["location"]["line"],
                        severity="warning",
                    )
                )


def hour_summary(cs: str, kc: str, line: int) -> Json:
    def parse_hours(value: str) -> tuple[float | None, list[Json], float | None]:
        own_match = re.match(r"^\d+(?:\.\d+)?", value)
        shared = [
            {"ka_id": ka, "hours": float(hours)}
            for hours, ka in re.findall(r"\+\s*(\d+(?:\.\d+)?)\s*\(([A-Z]+)\)", value)
        ]
        own = float(own_match.group()) if own_match else None
        return (
            own,
            shared,
            own + sum(s["hours"] for s in shared) if own is not None else None,
        )

    own, shared, gross = parse_hours(cs)
    own_ka, shared_ka, gross_ka = parse_hours(kc)
    return {
        "cs_core_raw": cs,
        "ka_core_raw": kc,
        "allocated_cs_core": own,
        "shared_cs_core": shared,
        "gross_cs_core": gross,
        "ka_core": own_ka,
        "shared_ka_core": shared_ka,
        "gross_ka_core": gross_ka,
        "location": location(line),
    }


def reconcile_hour_tables(result: Json, issues: list[Json]) -> None:
    """Record comparison basis; a source discrepancy is not a parser or schema failure."""
    totals: Json = {}
    for core, own_key, gross_key in (
        ("cs_core", "allocated_cs_core", "gross_cs_core"),
        ("ka_core", "ka_core", "gross_ka_core"),
    ):
        units = [u.get("core_hours", {}) for u in result["knowledge_units"]]
        allocated = sum(u.get(own_key) or 0 for u in units)
        gross = sum(u.get(gross_key) or 0 for u in units)
        groups = [g for g in result["hour_groups"] if g["core"] == core]
        mixed = [g for g in result["hour_groups"] if g["core"] == "cs_ka_core"]
        complete = (
            bool(groups) and not mixed and all(g["hours"] is not None for g in groups)
        )
        scalar_sum = sum(g["hours"] or 0 for g in groups)
        basis = (
            "allocated"
            if complete and scalar_sum == allocated
            else "gross"
            if complete and scalar_sum == gross
            else "not_comparable"
            if not complete
            else "discrepancy"
        )
        totals[core] = {
            "overview_allocated": allocated,
            "overview_gross": gross,
            "detail_scalar_sum": scalar_sum,
            "detail_component_sum": sum(
                sum(g.get("hour_components", [])) for g in groups
            ),
            "detail_basis": basis,
        }
        if basis in {"not_comparable", "discrepancy"}:
            issues.append(
                issue(
                    "hour-table-reconciliation",
                    f"{result['id']}:{core}",
                    f"Detailed table comparison: {basis}; scalar detail subtotal {scalar_sum}, overview allocated {allocated}, gross {gross}.",
                    result.get("location", {}).get("line", 1),
                )
            )
    result["hour_reconciliation"] = totals


def populate_dispositions(doc: WordHTML, result: Json, issues: list[Json]) -> None:
    after = result["knowledge_units"][-1]["location"]["line"]
    for index, block in enumerate(doc.blocks):
        if block.line <= after:
            continue
        if block.tag == "h1":
            break
        if block.tag == "h2" and block.text == "Professional Dispositions":
            for item in doc.blocks[index + 1 :]:
                if item.tag in {"h1", "h2", "h3"}:
                    break
                if not item.text:
                    continue
                if not item.text.startswith(("\u25cf", "\u2022", "o ")):
                    result["disposition_notes"].append(
                        {"text": item.text, "location": location(item.line)}
                    )
                    continue
                text = item.text.lstrip("\u25cf\u2022o ")
                name, separator, description = text.partition(":")
                if not separator or (". " in name):
                    name, separator, description = text.partition(". ")
                if not separator:
                    issues.append(
                        issue(
                            "disposition-format",
                            result["id"],
                            "Disposition does not have expected name/description structure.",
                            item.line,
                            severity="warning",
                        )
                    )
                result["dispositions"].append(
                    {
                        "name": name.strip(),
                        "description": description.strip() if separator else None,
                        "location": location(item.line),
                    }
                )
            return
    issues.append(
        issue(
            "missing-dispositions",
            result["id"],
            "No professional dispositions section found.",
            after,
            severity="warning",
        )
    )


def parse_catalog(doc: WordHTML) -> Json:
    """Extract the report's all-KA summary, not draft or web-site summary counts."""
    candidates = [
        t for t in doc.tables if "17 knowledge areas" in t.attrs.get("title", "")
    ]
    if len(candidates) != 1:
        raise ValueError("Could not uniquely identify the official KA summary table")
    entries: list[Json] = []
    for row in expand_rows(candidates[0])[1:]:
        if len(row) != 5:
            raise ValueError(f"Unexpected catalog row at line {row[0].line}")
        ka, title, count, cs, kc = (c.text for c in row)
        if not ka:
            continue
        if not count.isdecimal() or not cs.isdecimal():
            raise ValueError(f"Invalid KA summary row at line {row[0].line}")
        entries.append(
            {
                "id": ka,
                "title": title,
                "knowledge_unit_count": int(count),
                "cs_core_hours": int(cs),
                "ka_core_hours": int(kc) if kc.isdecimal() else None,
                "ka_core_raw": kc,
                "location": location(row[0].line),
                "inventory_status": "not_collected",
            }
        )
    if len(entries) != 17:
        raise ValueError(f"Expected 17 KAs; found {len(entries)}")
    return {
        "schema_version": "1.0.0",
        "curriculum_id": "cs2023",
        "knowledge_areas": entries,
    }
