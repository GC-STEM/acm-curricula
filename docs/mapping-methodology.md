# Mapping methodology

## Mapping readiness

`export_curricula.py` produces a version-qualified identifier index, KU
summaries, nested topics, illustrative learning outcomes, source
relationships, detailed table rows, and review queues. Check the staged
inventory status before using these files for decisions.

Run the export against the pinned HTML to audit cross-KA targets:

```powershell
python scripts/validate_curricula.py --require-reviewed
python scripts/export_curricula.py --source 'C:\path\CS2023-Report.htm'
```

The new `mapping-targets.csv` is a unified, version-qualified target index
with hierarchy, source text, source location, core designation, source
skill recommendations and evidence row IDs. Its source-specified skill
columns never represent local attainment. `mapping-readiness.json`
records the collected scope, identifier kinds, relationship resolution
and open source-review count. Relationship endpoints are version-qualified.
`not_collected` means the target is verified in the source catalog or
heading index but its detailed inventory is unavailable. Without
`--source`, uncollected KU targets are `unverified_target`, not presumed
missing. Invalid relationship endpoints block the export.

`schemas/mapping.schema.json` defines an independent mapping assertion
format for institutional curriculum metadata and resources such as zyBooks.
The curriculum reference includes a `cs2023:` qualified ID, entity kind,
and exact report fingerprint. The external reference identifies the other
system, entity ID and kind, version, source locator and available fingerprint.

The assertion records a relationship (`supports`, `covers`, `assesses`,
`prerequisite`, or `related`), coverage, separate skill attainment, evidence,
rationale and review status. Topic correspondence alone is insufficient to
establish full coverage or attained proficiency. `unknown` is preferable to
an unwarranted claim. Mapping data does not modify the canonical source.

The optional `coverage_basis` records whether a coverage claim is based
on planning, instructional material, assessment specification, observed
delivery, or observed attainment. Older assertions without a basis are
`unspecified`, not assumed to be observed. Reviewing a planned mapping
validates a correspondence in the intended design; it does not approve
the course, establish delivery, or demonstrate attained proficiency.
An explicit evidence basis other than observed attainment requires
local skill attainment to remain unknown, independently of publisher
skill recommendations.

```powershell
python scripts/validate_mappings.py .optional/cs2023/mappings/cs370-module-pilot.json
python scripts/validate_mappings.py .optional/cs2023/mappings/ai-concentration-competency-pilot.json
```

The validator checks schema, qualified curriculum ID, source fingerprint,
entity kind, hierarchy, distinct assertion IDs and external/target/relation
pairs, consistent external references, and approval constraints. The mapping
source reference must be separately verified by reviewers; it does not
establish validity of institutional content or external resource metadata.
`--require-reviewed` deliberately fails on candidate mappings.

### Declared external scope

A mapping document can optionally include `external_entities`, an array of
objects with the same `reference` shape as an assertion's
`external_reference`, source text, `parent_entity_id` (or null), and
`identifier_origin` (`source` or `local`). This permits inventorying even
entities that have no mapping assertions. A parent must exist in the same
system and version; cycles and conflicting assertion references fail
validation. Existing mapping documents without this optional field remain
supported. A source identifier is not necessarily an approved outcome.

### Mapping review and coverage diagnostics

```powershell
python scripts/validate_mappings.py .optional/cs2023/mappings/cs370-topic-lo-readiness-pilot.json
python scripts/export_mappings.py .optional/cs2023/mappings/cs370-topic-lo-readiness-pilot.json --output .optional/cs2023/mappings/cs370-readiness-reports
```

The report directory includes:

- `assertion-review.csv`: source and external evidence, mapping relationship,
  proposed coverage, local skill attainment, reviewer and rationale.
- `target-coverage.csv`: all collected curriculum records, including those
  with no direct assertion.
- `external-coverage.csv`: declared external scope and direct assertion
  counts; for legacy documents it lists only referenced external entities.
- `target-coverage-summary.csv`: counts by KA, kind, core and link status.
- `mapping-summary.json`: scope, review status and interpretation limits.

Use filters on kind, KA, core and mapping status. For example, choose
`AI`, `topic` and `cs_core` for an AI CS Core topic review. Do not
mix LO groups with assessable outcomes or count nested topics as equal
instructional hours. A candidate is not confirmed coverage. No direct
assertion is an item to investigate, not proof of a curricular gap.
No assertion is inherited through a parent, a cross-reference, or a
hierarchy. Reviewed covers and assesses claims are kept separate;
multiple partial claims are not summed to full coverage. Full coverage
requires an explicit covers or assesses assertion. Related, supporting
and prerequisite links do not establish full coverage.

The assertion export carries `coverage_basis`. Aggregate
`reviewed_covers_levels` and `reviewed_assesses_levels` are retained
for compatibility but combine bases. Use `reviewed_covers_by_basis`,
`reviewed_assesses_by_basis` and the explicit
`reviewed_planned_covers_levels` / `reviewed_planned_assesses_levels`
columns to distinguish them. Planned levels are design evidence, not
delivered or attained coverage.

Keep JSON as the editable canonical mapping, not the CSV outputs. Review
each assertion against the pinned source and appropriate institutional
instructional or assessment evidence; update coverage, local skill
attainment, evidence, rationale, status and reviewer in the mapping JSON.
Use `--require-reviewed` only once those reviews are complete.

## Pilot boundary

The earlier private pilots associate CS-370 modules and AI concentration
competencies with KUs. The readiness pilot adds direct candidate topic
and illustrative LO links using the current CS-370 planning snapshot,
and enumerates its course, competencies, mastery statements, module
descriptions and documented module LOs. It does not assert complete
coverage, independent assessment alignment, achieved skill levels,
ABET alignment, or coverage of uncollected KAs. Missing explicit module
LOs remain missing. A course-level candidate crosswalk is not a program
gap analysis: prerequisite and concentration-course coverage must be
verified separately.
Keep all institutional mapping data in approved private storage.
