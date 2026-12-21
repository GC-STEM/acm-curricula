# Collection and manual review

## Source acquisition

Use the official [HTML report](https://csed.acm.org/wp-content/uploads/2025/11/CS2023-Report.htm)
from the endorsed edition, referenced by DOI `10.1145/3664191`. Keep the
original downloaded file outside Git. The collector hashes the exact bytes,
records the official URL, local filename, processing time and optional
acquisition date. `--source-date` should contain a known acquisition date,
not an inferred publication or revision date.

## Initial extraction

```powershell
python scripts/collect_curricula.py --source 'C:\path\CS2023-Report.htm' --only ai al msf sep se
python scripts/export_curricula.py
```

Read `.optional/cs2023/exports/review-queue.csv` or the more detailed
`curricula/cs2023/knowledge-areas/ai/review.json` inside the staging tree.
Locate each issue in the exact source using its HTML line number. The CSV
contains the body and table wording and a JSON Pointer to the draft record
when available. The source hash pins the queue to the exact saved snapshot.

## Record a manual decision

Each KA has its own `curricula/cs2023/knowledge-areas/<ka>/decisions.json` ledger.
Copy the SHA-256 from the review report into `source_sha256` before adding
entries. Do not edit any generated JSON. Each decision includes:

- A unique decision ID, reviewer, date, rationale and source locator.
- One or more exact review issue IDs from the current generated queue.
- `accept_source` to keep the extracted value (including an omitted value),
  `patch` to make an explicit, guarded change, or `align_table` to reconstruct
  manual detailed-table associations from the pinned source.
- `patches`: for `accept_source`, use an empty array. For a patch, use JSON
  Pointers with `replace`, `add`, or `remove`. Replace and remove require
  the original `expected` value; add is only allowed for an absent object
  key or appending to a list (`/-`).

For `align_table`, leave `patches` empty and provide `alignments` with each
affected `row_id` and its complete approved list of `links`. Every link names
an existing body `topic_id`, exact `topic_lines` in the table's topic cell,
and exact `skill_lines` in that row's skill cell. Leave `skill_lines` empty
when the source provides no clear recommendation for the linked entry.
Several links can share a source paragraph or a group-level skill label.
The collector verifies locators and core tiers, replaces prior associations
for those rows, retains all raw cells, and recalculates coverage without
inventing skill values or copying publisher text into the tracked ledger.
Unknown body recommendations remain empty. See the approved AL ledger
for an example with clustered and renumbered table entries.

Example for a synthetic wording discrepancy (replace all placeholders with
actual queue values and reviewer details):

```json
{
  "id": "D-001",
  "reviewer": "Reviewer name",
  "date": "YYYY-MM-DD",
  "rationale": "Verified corresponding topic; retain body wording.",
  "source_locator": "Official HTML, source lines ...; PDF page ...",
  "issue_ids": ["exact-review-issue-id"],
  "action": "accept_source",
  "patches": []
}
```

Example patch object (illustrative only):

```json
{
  "op": "replace",
  "path": "/knowledge_units/0/topics/0/text",
  "expected": "Original extracted text",
  "value": "Source-verified correction"
}
```

Do not fill a missing source value from intuition. If a reviewer chooses a
locally assigned value, identify that fact in the rationale and cite the
supporting evidence; the ledger remains separate from the source-derived
record. Multiple affected issues can be acknowledged in one decision.

Run collection again with the identical source and ledger. Decisions for a
changed source fingerprint, unknown issue IDs, or stale expected values fail.
The resolved issue records identify their decision IDs; unreviewed records
remain visible. Run export again to refresh the review queue.

```powershell
python scripts/collect_curricula.py --source 'C:\path\CS2023-Report.htm' --only ai al msf sep se
python scripts/validate_curricula.py --require-reviewed
```

A nonzero exit from the last command blocks promotion. Even when it passes,
publication requires separate review of the applicable redistribution terms
and institutional approval. M1/M2 does not implement automated promotion.

## M3–M6 review notes

Use `exports/review-summary.csv` to prioritize grouped issues, then
`exports/review-queue.csv` to inspect exact individual IDs. The detailed
`exports/core-topic-rows.csv` and canonical JSON preserve raw AL compound
rows and MSF combined ranges. For a multi-issue decision, cite the source
and list each exact issue ID, without inventing skills or renumbering topics.
Do not approve discrepancies merely to make the inventory appear complete.

Private reviewer notes or patches containing source text must stay outside
public Git. For a separate private ledger use `--only <ka> --decisions
<path>`; otherwise the collector reads the KA ledger scaffold. Existing
snapshots are retained across subset runs only on the same source hash.
Review status is independent of structural validation success.
