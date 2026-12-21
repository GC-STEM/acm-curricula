# ACM Curricula Inventory

GC-STEM's version-aware inventory of ACM and partner computing curriculum
recommendations. Initial implementation: CS2023, prioritizing AI and related
AL, MSF, SEP, and SE Knowledge Areas (KAs).

## Collect and validate

Python 3.12+ is recommended. From the repository root:

```powershell
python -m pip install -r requirements-dev.txt
python scripts/collect_curricula.py --source 'C:\path\CS2023-Report.htm'
python scripts/validate_curricula.py
python scripts/export_curricula.py --source 'C:\path\CS2023-Report.htm'
```

Default output: `.optional/cs2023/`, ignored by Git. The collector supports
`--only ai al msf sep se` and retains other collected KAs on incremental runs
only if the exact source fingerprint matches. Use a new output directory for
a changed source. M1/M2's older `.optional/cs2023-ai/` remains untouched.

See [collection guide](docs/collection-guide.md) for adjudication; use
[architecture](docs/data-architecture.md) and
[mapping methodology](docs/mapping-methodology.md) for crosswalk development.
No extracted report text, institutional course materials, or mappings are
published automatically.

The mapping-ready exports include `mapping-targets.csv` and
`mapping-readiness.json`. Validate local mapping assertions with
`scripts/validate_mappings.py` and generate direct-only private review and
coverage reports with `scripts/export_mappings.py`. Uncollected KAs and
unreviewed candidate mappings are not evidence of curriculum gaps.

## Verification

```powershell
$env:CS2023_HTML = 'C:\path\CS2023-Report.htm'
python -m unittest discover -s tests -v
python -m ruff check scripts tests
python scripts/validate_curricula.py --schema-only
python scripts/validate_curricula.py --require-reviewed
```

The final command deliberately fails while review issues remain open.
GitHub Actions runs offline parser tests, lint, and schema checks on tracked
metadata; full-source regression tests require a locally saved report.
This is a GC-STEM inventory, not an official ACM publication.
