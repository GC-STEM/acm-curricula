# Metadata scheme

Schemas use JSON Schema draft 2020-12. The v1.1.0 KA inventory adds raw
core-topic rows, mapping status, hour reconciliation, shared KA Core hours,
and hierarchical illustrative learning-outcome roles. The inventory schema
recognizes v1.0.0 AI files for read compatibility; v1.1.0 is used for new
collection. Catalog/edition, source manifest and review schemas use their
existing versions; mapping assertions have an independent v1.0.0 schema.

The common/provenance/resource-reference schemas describe shared building
blocks; runtime document schemas are self-contained for offline validation.
Semantic validation separately checks identifiers, parents, table/row
links, KU counts, allocated hours, source hash and review-state consistency.
A source discrepancy is retained in the review report; schema and semantic
success are not equivalent to manual acceptance.
