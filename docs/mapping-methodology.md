# Mapping methodology

## Mapping readiness

`export_curricula.py` produces a version-qualified identifier index, KU
summaries, nested topics, illustrative learning outcomes, source
relationships, detailed table rows, and review queues. Check the staged
inventory status before using these files for decisions.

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

```powershell
python scripts/validate_mappings.py .optional/cs2023/mappings/cs370-module-pilot.json
python scripts/validate_mappings.py .optional/cs2023/mappings/ai-concentration-competency-pilot.json
```

The validator checks schema, qualified curriculum ID, source fingerprint,
entity kind, distinct assertion IDs, and approval constraints. The mapping
source reference must be separately verified by reviewers; it does not
establish validity of institutional content or external resource metadata.
`--require-reviewed` deliberately fails on candidate mappings.

## Pilot boundary

The private pilot maps current CS-370 module descriptions and AI
concentration proposal competencies to candidate KUs. It does not assert
complete coverage of any topic, independent assessment alignment, achieved
skill levels, ABET alignment, or coverage of uncollected KAs. Use it as a
starting point for a reviewed topic-level mapping and gap/overlap analysis.
Keep all institutional mapping data in approved private storage.
