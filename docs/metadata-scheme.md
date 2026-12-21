# Metadata scheme

The schemas use JSON Schema draft 2020-12. Common vocabulary and standalone
provenance/resource-reference schemas describe shared building blocks; the
AI, edition, source, review and decision schemas are self-contained so they
can be used by offline JSON Schema validators without resolving external URLs.
Semantic validation separately checks IDs, parents, cross-table links, KU
counts, and hour reconciliation. Schema changes must be versioned and tested.
