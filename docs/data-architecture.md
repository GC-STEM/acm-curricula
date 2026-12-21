# Data architecture

## Canonical representation

The staged tree contains a global curriculum index, edition metadata with
all 17 CS2023 KAs, a source manifest, an AI KA inventory, and a review report.
JSON is canonical; CSV is a derived view, never a source of truth.

The KA inventory contains KUs, topics, illustrative learning outcomes,
professional dispositions, instructional-hour groups and relationships.
Topic paths preserve decimal/alphabetic/Roman components; topics have parent
IDs and retain the body's core classification. The qualified external ID
is `cs2023:<topic-id>`; LO IDs include a local `:LO:` discriminator. Neither
locally assigned identifiers nor a normalized label implies ACM endorsement.

Skill levels are sourced from the separate table and retain row evidence.
A set in `skill_levels` describes the matched table row's recommendation;
when multiple levels appear, it does not prove every level applies to every
individual nested topic. No skill level is inferred for illustrative LOs.
An empty skill array means no explicit value matched, not zero proficiency.

The overview hour table gives allocated CS Core hours and separately
identified shared hours. Group records correspond to distinct physical
hour cells in the detailed table, avoiding repeated counting from rowspan.
AI's benchmark is 12 allocated CS Core plus 4 shared, 16 gross, and 18 KA
Core. Shared hours are already represented elsewhere in the curriculum.
A blank unit-hour cell remains null; it is not a numeric zero.

All source locators reference the official HTML, with a one-based physical
line number and an anchor where the source contains one. The source manifest
contains the exact SHA-256. Local and live copies can differ in bytes; a hash
change invalidates manual decisions until reviewed.

## Design boundaries

Core-topic and skill-table extraction, disposition collection, shared-hour
relationships, and catalog metadata are implemented for AI. Additional KA
format variations, full competency examples, math requirements, course
packaging suggestions, release comparison and institutional mapping are
future work. Other KAs are indexed, not fully inventoried. The parser's AI
implementation is a regression baseline for generalization.
