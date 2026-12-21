# ACM Curricula Inventory

GC-STEM's version-aware inventory of ACM and partner computing curriculum
recommendations. Initial implementation: CS2023, prioritizing Artificial
Intelligence (AI) and its relationships to other knowledge areas.

## M1/M2 workflow

Python 3.12+ is recommended. From the repository root:

```powershell
python -m pip install -r requirements-dev.txt
python scripts/collect_curricula.py --source 'C:\path\CS2023-Report.htm' --only ai
python scripts/validate_curricula.py
python scripts/export_curricula.py
```

The default output is `.optional/cs2023-ai/`, intentionally ignored by Git.
No source HTML or extracted report text is automatically published. The
`catalog/` and `curricula/` directories in that staging tree mirror the intended
repository layout. Review the output before any controlled promotion.

Use `--live` instead of `--source` if direct network access is available.
See [collection guide](docs/collection-guide.md) for review decisions and
[architecture](docs/data-architecture.md) for identifiers and hour semantics.

## Verification

```powershell
$env:CS2023_HTML = 'C:\path\CS2023-Report.htm'
python -m unittest discover -s tests -v
python -m ruff check scripts tests
python scripts/validate_curricula.py --require-reviewed
```

The final command deliberately fails while review issues remain open.
This is a GC-STEM inventory, not an official ACM publication.
