# Data architecture

## Canonical representation

The staged tree contains a global curriculum index, edition metadata with
all 17 CS2023 KAs, a source manifest, per-KA inventories and review reports.
JSON is canonical; CSV is a derived view, never a source of truth. Five KAs
(AI, AL, MSF, SEP, SE) are included in the v1.1.0 reference implementation.

A KA inventory contains KUs, topics, illustrative learning-outcome
occurrences, professional dispositions, instructional-hour groups and
relationships. Topic paths preserve decimal/alphabetic/Roman components;
topics retain the body's core classification. The qualified external ID is
`cs2023:<publisher KU code and topic path>`. LO IDs include a local `:LO:`
discriminator. Hierarchical LO labels are distinguished as `group` versus
leaf `outcome`; do not count a group label as an assessable learning outcome.
A heading consisting only of a KU code retains `source_heading` separately
from its locally normalized display title.

Body of Knowledge `cross_references` link only to actual KU headings in the
endorsed report, including KAs not yet collected. Ordinary hyphenated
technical terms are not KU identifiers, and remain unaltered in source
text. Explicit references without a matching KU heading generate a review
item rather than an inferred correction. References present only in the
detailed table remain in the separate table evidence; they are not
attributed to the Body of Knowledge.

Skill levels are sourced from the separate detailed table and retain row
evidence. `skill_coverage=direct_table` matches an explicitly identified
source row; `parent_table` signals only that an ancestor appears, without
inheriting its skill levels. `unmatched` identifies core topics lacking an
explicit mapping; `not_applicable` indicates non-core or other unspecified
records. Multiple row-level skill values do not establish individually
assigned proficiency. No skill level is inferred for illustrative LOs.
Mixed `CS/KA` table rows are represented as `cs_ka_core` evidence; the body
classification remains unchanged, because the KA treatment can extend the
same topic at greater depth. For mixed rows, `skill_levels_by_core` in each
topic and its source-row evidence retains separate CS Core and KA Core lists.
The canonical `skill_levels` corresponds to the body's topic classification,
not a union of both tiers. An unqualified mixed-row list applies to both
tiers. Incomplete tier-qualified lists generate a review item. The
`topics.csv` export includes separate `cs_core_skill_levels` and
`ka_core_skill_levels` columns for source-specified recommendations.
These still represent row-level evidence, not independently assigned
topic or LO proficiency. Institutional mapping uses the separate
`skill_attainment` field.

The overview hour table gives independently allocated and shared CS Core
and KA Core hours, with raw cells preserved. Detailed-table group records
refer to distinct physical hour cells, avoiding double-counting rowspans.
The new `core_topic_rows` preserves every cell, including blank paragraphs
that may matter in compound rows; linked topic IDs are recorded separately.
Non-scalar values (ranges, multiple allocations, included-in-other-KA
hours) remain raw evidence; numeric paragraphs are recorded as components,
not automatically summed into an allocation. `hour_reconciliation` records
allocated and gross overview values, independently comparable scalar
subtotal, raw numeric component subtotal and the comparison basis.

AI's benchmark: 12 allocated CS Core, 4 shared, 16 gross, and 18 KA Core.
AL contains compound cross-KU skill rows and detailed CS-only allocations;
the approved AL alignment uses pinned topic and skill paragraph locators in
the decision ledger, reconstructs the original source evidence locally, and
does not treat a group recommendation as independently assigned to each
topic. It recovers explicit source row evidence for 69 of 90 CS Core topics,
with 12 parent-context and nine unmatched topics. All 38 KA Core topics
have unspecified source skill levels; AL-SEP is included in SEP hours.
AL's overview allocates 32 CS Core and 32 KA Core hours. Its source prose
specifies nine additional CS Core hours counted in SDF and three in MSF;
these are recorded as shared in AL-Foundational and the KU-derived gross
reconciliation (44 CS Core hours), without changing the raw overview totals.
The detailed numeric components total 40 and remain non-comparable.

MSF includes combined CS/KA ranges. The approved MSF ledger reconciles
these to the explicit overview allocations without treating either endpoint
as a separately additive hour value; SE has nonmatching KA Core allocations
in different tables. Its approved ledger documents the overview basis
(21 allocated, four shared) and preserves the conflicting detailed
scalar subtotal of 23. These are reviewable source issues,
not evidence of malformed JSON. A blank source cell is not numeric zero.

Each source locator has a source ID, one-based physical line number and
anchor where available. The source manifest records exact SHA-256. A hash
change invalidates manual decisions and requires a new staged snapshot.
