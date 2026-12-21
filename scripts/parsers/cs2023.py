"""Parse the CS2023 Word-HTML knowledge model and core-topic tables."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

Json = dict[str, Any]
ID = re.compile(r"^([A-Z]+-[A-Za-z][A-Za-z0-9/-]*):\s*(.+)$")
REF = re.compile(r"\b[A-Z]{2,4}-[A-Za-z][A-Za-z0-9/-]*\b")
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
    value = re.sub(r"[\s-]+", "", text.strip().rstrip(":"), flags=re.IGNORECASE).lower()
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


def parse_unit(heading: Block, blocks: list[Block], issues: list[Json]) -> Json:
    match = ID.fullmatch(heading.text)
    assert match is not None
    ku, title = match.groups()
    anchor = heading.anchors[0] if heading.anchors else None
    unit: Json = {
        "id": ku,
        "title": title,
        "location": location(heading.line, anchor),
        "topics": [],
        "learning_outcomes": [],
        "notes": [],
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
            if mode == "topic":
                core = kind
            else:
                outcome_core = kind
            stack.clear()
            continue
        parsed = marker(block)
        if parsed is None:
            unit["notes"].append(
                {"text": text, "location": location(block.line), "section": mode}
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
            elif not re.match(r"^\(?(Note\b|See also:)", text, re.IGNORECASE):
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
            record.update(
                {
                    "core": core,
                    "parent_id": f"{ku}:{'.'.join(stack[:-1])}"
                    if len(stack) > 1
                    else None,
                    "skill_levels": [],
                    "skill_evidence": [],
                    "cross_references": sorted(set(REF.findall(content)) - {ku}),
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
            unit["learning_outcomes"].append(record)
    return unit


def parse_ka(doc: WordHTML, ka: str) -> tuple[Json, list[Json]]:
    issues: list[Json] = []
    units: list[Json] = []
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
        units.append(parse_unit(heading, doc.blocks[index + 1 : end], issues))
    result: Json = {
        "curriculum_id": "cs2023",
        "id": ka,
        "title": "Artificial Intelligence" if ka == "AI" else ka,
        "knowledge_units": units,
        "hour_groups": [],
        "core_hours": {},
        "dispositions": [],
        "relationships": [],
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
    for row in expand_rows(table)[1:]:
        if len(row) < 3:
            continue
        name, cs, kc = (cell.text for cell in row[:3])
        if name.casefold().startswith("total"):
            result["core_hours"] = hour_summary(cs, kc, row[0].line)
            continue
        unit = units.get(name.casefold())
        if unit is None:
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
        if len(row) != 5:
            issues.append(
                issue(
                    "unexpected-skill-row",
                    ka,
                    f"Expected five columns, found {len(row)}.",
                    row[0].line,
                )
            )
            continue
        ku_cell, topic_cell, skill_cell, core_cell, hour_cell = row
        refs = REF.findall(ku_cell.text)
        ku_ids = [ref for ref in refs if ref in units]
        if len(ku_ids) != 1:
            issues.append(
                issue(
                    "unmatched-skill-ku",
                    ka,
                    f"Cannot resolve KU cell: {ku_cell.text!r}.",
                    ku_cell.line,
                )
            )
            continue
        ku = ku_ids[0]
        unit = units[ku]
        core = {"CS": "cs_core", "KA": "ka_core"}.get(core_cell.text.upper())
        skill_levels = [
            name
            for name in SKILLS
            if re.search(rf"\b{name}\b", skill_cell.text, re.IGNORECASE)
        ]
        if not core or not skill_levels:
            issues.append(
                issue(
                    "ambiguous-skill-row",
                    ku,
                    f"Core={core_cell.text!r}, skills={skill_cell.text!r}.",
                    topic_cell.line,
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
                "hours": float(hour_cell.text)
                if re.fullmatch(r"\d+(?:\.\d+)?", hour_cell.text)
                else None,
                "topic_ids": [],
                "location": location(hour_cell.line),
            },
        )
        if ku not in group["ku_ids"]:
            group["ku_ids"].append(ku)
        group["shared_with"] = sorted(
            set(group["shared_with"]) | (set(refs) - set(ku_ids))
        )
        stack: list[str] = []
        by_number: dict[str, list[Json]] = {}
        for topic in unit["topics"]:
            by_number.setdefault(topic["number"], []).append(topic)
        for block in topic_cell.blocks:
            if not block.text:
                continue
            item = marker(block)
            if item is None:
                issues.append(
                    issue(
                        "unparsed-skill-topic",
                        ku,
                        "Numbered topic in skill table could not be decoded.",
                        block.line,
                    )
                )
                continue
            level, label, content = item
            stack = stack[: level - 1] + [label]
            number = ".".join(stack)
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
            if topic["core"] != core:
                issues.append(
                    issue(
                        "core-conflict",
                        topic["id"],
                        "Body and skill table core designations differ.",
                        block.line,
                    )
                )
            # Compare text conservatively; capture disagreements rather than overwrite body text.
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
            topic["skill_levels"] = sorted(
                set(topic["skill_levels"]) | set(skill_levels)
            )
            topic["skill_evidence"].append(
                {
                    "location": location(block.line),
                    "skill_levels": skill_levels,
                    "hours_group_id": group["id"],
                    "table_text": content,
                    "scope": "table_row",
                }
            )
            if topic["id"] not in group["topic_ids"]:
                group["topic_ids"].append(topic["id"])
    result["hour_groups"] = list(groups.values())
    for unit in units.values():
        for shared in unit.get("core_hours", {}).get("shared_cs_core", []):
            result["relationships"].append(
                {
                    "type": "shared_core_hours",
                    "from_id": unit["id"],
                    "to_id": shared["ka_id"],
                    "hours": shared["hours"],
                    "location": unit["core_hours"]["location"],
                }
            )
    for unit in units.values():
        for topic in unit["topics"]:
            if topic["core"] in {"cs_core", "ka_core"} and not topic["skill_levels"]:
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
    """Keep blank allocations distinct from zero and retain the original cell values."""
    own_match = re.match(r"^\d+(?:\.\d+)?", cs)
    shared = [
        {"ka_id": ka, "hours": float(hours)}
        for hours, ka in re.findall(r"\+\s*(\d+(?:\.\d+)?)\s*\(([A-Z]+)\)", cs)
    ]
    own = float(own_match.group()) if own_match else None
    ka_hours = float(kc) if re.fullmatch(r"\d+(?:\.\d+)?", kc) else None
    return {
        "cs_core_raw": cs,
        "ka_core_raw": kc,
        "allocated_cs_core": own,
        "shared_cs_core": shared,
        "gross_cs_core": own + sum(x["hours"] for x in shared)
        if own is not None
        else None,
        "ka_core": ka_hours,
        "location": location(line),
    }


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
                text = item.text.lstrip("●•o ")
                name, separator, description = text.partition(":")
                if not separator:
                    issues.append(
                        issue(
                            "disposition-format",
                            result["id"],
                            "Disposition does not have expected name/description structure.",
                            item.line,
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
