# FIBO → OKF conversion design

Captured from the research report
(`~/workspace/goals/grow-okf-runtime-adoption/files/OKF-ecosystem-research-2026-11-28.md`,
section "Materials for our next work (b)") so the converter (part 3) can be
built without re-reading the report. The design follows the DataOpsLabs
reference architecture "Self-Evolving Financial Ontologies" (~15 Nov 2026),
Section 4.4 ("Delivering FIBO to agents: OKF as the knowledge layer") and
Section 8 ("FIBO alignment, the OWL → OKF compilation approach, SHACL
validation"):

https://blog.dataopslabs.com/self-evolving-financial-ontologies-how-multi-agent-ai-learns-to-discover-enterprise-schemas-from-financial-documents

That piece is a reference architecture, explicitly "not a description of any
employer's production system" — not a shipped tool. No public FIBO→OKF
converter was found.

## 1. Direction: compile OKF *from* OWL, never the reverse

OWL stays the source of truth for meaning; OKF is the agent-friendly view
generated from it. Re-run the compiler per FIBO release. Never hand-edit a
generated bundle to "fix" meaning — fix the compiler or the mapping, then
regenerate.

## 2. Pin the FIBO release

- Record the pinned release in frontmatter, e.g. `fibo_release: "2026Q3"`.
- Set `stale_after` to the **next** FIBO release, so bundles go stale on
  schedule (FIBO publishes quarterly: Production at quarter-end,
  Development in real time).
- **Open decision for part 3:** which release to pin first. The `2026Q3`
  value above is only the report's example format, not a chosen pin. Record
  the chosen release in the bundle's root `index.md` and in `log.md` when
  part 3 picks it.

## 3. One concept file per FIBO class

- One `.md` file per FIBO class, e.g. `type: Ontology Class`,
  `title: Credit Agreement`.
- `resource:` is the canonical IRI, e.g.
  `https://spec.edmcouncil.org/fibo/ontology/...`.
- The class definition is the body prose (one to three paragraphs: what the
  concept is, its scope, how it is used, its caveats — per the
  `okf-generate` skill).
- Stable lowercase file names; never two paths differing only by case; never
  name a concept `index.md` or `log.md` (reserved at every level).
- Concept ID is the file path without `.md`; group concepts in directories
  by kind/domain (mirroring the FIBO domain folders where sensible).

## 4. Typed relations go in `x-fibo-*` extension keys

Plain OKF links are untyped and cannot carry FIBO semantics — do not flatten
semantics into prose only.

- OKF v0.3 blesses extension keys of the form `x-<producer>-<name>`, and
  consumers must preserve unknown keys. Use `x-fibo-*` keys for typed edges,
  e.g. subclass / property edges and restrictions such as:
  `fibo_restrictions: ["hasContractParty some Creditor", ...]`.
- Keep ordinary OKF body links as well (relative Markdown links, once per
  section) so the bundle stays navigable on GitHub; the extension keys carry
  the machine-readable typing, the links carry the human-readable graph.
- Path fields (`resource`, `sources[].resource`, `superseded_by`, …) use a
  leading `/` for bundle-root-relative paths, per v0.3.

## 5. Trust fields carry the compiler's audit trail

- `generated: {by: fibo-okf-compiler/1.0, at: ...}` — the compiler is the
  producer; bump the compiler version when its mapping changes.
- `verified:` with a `process:owl-consistency-check` entry (the OWL-side
  consistency check) and a `human:ontology-steward` entry (only when a named
  steward actually confirmed the content — never infer an id; without one,
  record no human verification and say why, per the `okf-generate` skill).
- Only current verifications count: a verification is current only when its
  `at` is at/after `generated.at`. A change in meaning needs a new
  verification.
- `status: stable / draft / deprecated` mirrors the FIBO concept lifecycle
  (recent FIBO releases removed long-deprecated concepts). Omit `status`
  for stable content. For removed/renamed FIBO concepts, keep a deprecated
  concept at the old path with `superseded_by` pointing at the replacement.

## 6. SHACL validates the graph that OKF cannot

- Example: "every facility must have exactly one currency". The OWL/SHACL
  source is what validators enforce; the OKF bundle is what agents read.
- Run SHACL validation (e.g. `pyshacl` for Python, TopBraid for Java) as
  part of the converter pipeline, in addition to `validate.py`.

## 7. Three layers, explicit mappings

1. **Industry ontology** — FIBO, pinned release.
2. **Enterprise schema** — your concepts / extensions.
3. **Extraction profiles** — how to find each attribute in a document type.

Mappings carry a state: `exact` / `close` / `extension` / `unmapped` /
`rejected`. Record the mapping state per concept (in an `x-fibo-*` key or in
the converter's mapping table — part 3 decides; do not silently drop
unmapped concepts).

## 8. Source material for the converter (part 3 inputs)

- FIBO repo: https://github.com/edmcouncil/fibo — domains (top-level
  folders): FND (Foundations), BE (Business Entities), FBC (Financial
  Business & Commerce), SEC (Securities), DER (Derivatives), LOAN, IND
  (Indices & Indicators), MD (Market Data), CAE (Corporate Actions and
  Events), BP (Business Process), plus ACTUS and EXMP.
- `catalog-v001.xml` — Protégé import catalog; resolves `owl:imports`
  transitively.
- `AboutFIBOProd.rdf` / `AboutFIBOProd-TBoxOnly.rdf` — the
  whole-Production import closures; **the right input, not individual
  files**.
- `ONTOLOGY_GUIDE.md` — contribution rules.
- FIBO in triple form for quick experiments: Hugging Face
  `wikipunk/fibo2023Q3` (N-Triples, loadable with `rdflib`; 2023Q3
  snapshot, so stale, but the smallest runnable FIBO).
- Browsable at https://spec.edmcouncil.org/fibo/ (FIBO Viewer); OWL
  downloads at https://spec.edmcouncil.org/fibo/page/owl; OMG formal spec
  https://www.omg.org/spec/EDMC-FIBO/FBC/1.0/PDF.
- FIBO: MIT-licensed, OWL 2, developed by the EDM Council (now EDM
  Association, after acquiring OMG's assets 1 Oct 2025), standardized by OMG.

## 9. Tooling

- OWL side: Python `rdflib` (parse RDF/XML + Turtle + N-Triples); Apache
  Jena `riot` (format conversion); Protégé 5.6.1 (authoring/verification);
  SHACL validators (`pyshacl`, TopBraid).
- OKF side: v0.3 spec (conformance §, extension keys, `okf_version`,
  `superseded_by`, `license` on the bundle index); the skills in this repo
  (`skills/okf-generate`, `skills/okf-consume`); OKF Runtime as the consumer
  that will read the produced bundles — its `trust`, `lint-links`, and
  `graph` commands are the acceptance checks for converter output, alongside
  `validate.py` and optionally `okf-schema`
  (https://pypi.org/project/okf-schema/).
- Related prior art: embabel `realm import owl` (OWL→structured conversion
  incl. FIBO-style class restrictions read as edges/properties; `--mode
  schema` vs `--mode terminology` is the right split — a few dozen classes
  = schema mode, thousands of classes = terminology mode); FIB-DM (FIBO as
  a conceptual data model, 1,000+ entities, https://fib-dm.com/data-model-download/).

## 10. Suggested first slice

One FIBO domain → compile to an OKF bundle → validate with OKF Runtime +
`okf-schema` → propose it as the first `usecases/fibo/` contribution to the
upstream org repo (the folder does not exist yet as of 28 Nov 2026 — first
mover advantage, and the v0.3 launch post explicitly invites use-case PRs).

- **FND Foundations** is the smallest dependency root.
- **LOAN or SEC** are the most demoable.
- Part 3 picks the domain; the choice and the pinned release go in the
  bundle's root `index.md` and `log.md`.

## 11. What part 3 needs to decide (open items)

- Which FIBO release to pin first (see §2).
- Which domain is the first slice (see §10).
- Where the mapping state (§7) is recorded: `x-fibo-*` frontmatter key vs.
  a converter-side mapping table.
- Compiler version string (`fibo-okf-compiler/1.0` is the report's example,
  not a fixed version).
