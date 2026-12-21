# Repository agent and contributor instructions

- Treat the endorsed CS2023 report as the authoritative source for this edition.
- Do not conflate source material, parser normalization, or institutional mapping.
- Preserve publisher KU codes, numbered topic paths, source locators, and source
  fingerprints; use locally assigned IDs only where the source has no such ID.
- Do not silently repair conflicting, ambiguous, or missing source information.
  Generate a review item and apply approved decisions reproducibly.
- Never edit the generated inventory to resolve an extraction issue. Edit the
  parser or the decision ledger, then regenerate and validate.
- Preserve original and shared core-hour allocations. Do not sum repeated
  values in merged cells or treat a row-group skill level as an individually
  assigned topic or learning-outcome skill level.
- Preserve the existing Git configuration and organizational policies. Never
  publish the extracted source or private institutional data without approval.
- Run tests, schema validation, semantic validation, and lint checks before
  proposing a change. A draft passing validation is NOT an approved inventory.
