#!/usr/bin/env python3
"""FIBO -> OKF compiler (fibo-okf-compiler).

Reads one FIBO module (RDF/XML) from a pinned FIBO release and emits an
OKF v0.3 bundle: one ``.md`` concept file per class defined in the module,
plus a bundle-root ``index.md``, a ``log.md`` entry, and a machine-readable
``provenance.json`` manifest (source repo URL + git revision, per-file
SHA-256 hashes, compiler version + script digest, dependency versions).

Design: ``docs/CONVERSION-DESIGN.md`` in the fibo-okf-converter repo.
Provenance recording follows the owl2okf pattern (``compiler.py`` in the
spomytkin/fibo-okf fork): the actual git revision of the source checkout,
per-file source hashes, and dependency versions -- adapted here, since the
mapping rules live in this script, whose SHA-256 is the mapping digest.

Rules implemented here:

* OWL stays the source of truth; OKF is compiled from it, never hand-edited
  to fix meaning. Re-run per FIBO release.
* One concept file per FIBO class, ``type: Ontology Class``, ``resource:``
  the canonical IRI, the class definition as body prose. The stems
  ``index`` and ``log`` are reserved for the bundle manifest/log, so a
  class slugging to one of them is emitted as ``index-concept.md`` /
  ``log-concept.md`` instead of being overwritten by the manifest.
* OKF 0.3 hygiene: ``okf_version`` appears only in the bundle-root
  ``index.md`` (§8.1); the release is recorded as the ``x-fibo-release``
  extension key (a bare ``fibo_release`` would be flagged by the upstream
  validator, I203). Typed relations go in ``x-fibo-*`` extension keys
  (``x-fibo-subclass-of``, ``x-fibo-restrictions``, ``x-fibo-imports``);
  body links carry the human-readable graph.
* Restrictions and anonymous subclass expressions render structurally and
  recursively (``hasBorrower some (isPlayedBy some LegalEntity)``,
  ``(comprises some SecurityAgreement or comprises some Guaranty)``):
  nested blank-node fillers, ``owl:unionOf`` / ``owl:intersectionOf`` /
  ``owl:complementOf`` / ``owl:oneOf``, ``owl:hasValue``, qualified and
  unqualified cardinality, and datatype facets are all rendered from
  their structure, never as blank-node ids, so output is deterministic
  across rebuilds. Named fillers are also recorded as full IRIs in
  ``x-fibo-filler-iris`` so graph / reverse-reference consumers can
  resolve them unambiguously; anonymous non-restriction subclass
  expressions go in ``x-fibo-subclass-expressions``.
* Only classes defined in the module's own namespace are emitted as
  concepts. ``owl:Class`` blocks in the module files that only add
  restrictions to classes defined elsewhere (e.g. OMG Commons) are NOT
  emitted -- they have no label or definition here -- and are recorded in
  the bundle log instead.
* ``owl:imports`` are recorded as ``x-fibo-imports`` and NOT resolved: the
  compiler follows imports within the module only and never walks the
  whole FIBO tree.
* Trust: ``generated`` records this compiler; ``verified`` records a
  ``process:owl-consistency-check`` entry only when the parse actually
  succeeded. What that check covers (no OWL reasoner is run): the RDF/XML
  parses, every emitted class has a label and a definition, every
  restriction and anonymous subclass expression renders structurally
  (no blank-node ids), and every subclass IRI is absolute. No
  ``human:`` verification is recorded -- no steward has confirmed
  this output.

Requires ``rdflib`` (``pip install rdflib``). If rdflib is unavailable the
script fails with a clear message instead of producing output; a stdlib
``xml.etree`` fallback for the RDF/XML subset was not needed (rdflib
installed cleanly) and is not implemented.

Usage:
    python3 fibo_to_okf.py --fibo-dir <fibo-checkout-at-pinned-release> \\
        --domain FND --module Organizations --out <bundle-dir> \\
        --release 2026Q3 --stale-after 2026-12-31 \\
        --compiler-version 0.2.0

    --release-commit overrides the git revision auto-discovered from
    --fibo-dir. --generated-at pins generated.at/verified[].at for
    reproducible builds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import rdflib
    from rdflib import BNode, Graph, Literal, URIRef
    from rdflib.namespace import OWL, RDF, RDFS, SKOS, XSD
except ImportError:  # pragma: no cover - rdflib is a hard requirement
    sys.exit(
        "fibo_to_okf.py: rdflib is required but not installed "
        "(pip install rdflib). Refusing to emit output from an "
        "unparsed source. No stdlib fallback is implemented."
    )

COMPILER_NAME = "fibo-okf-compiler"
EXPLANATORY_NOTE = URIRef(
    "https://www.omg.org/spec/Commons/AnnotationVocabulary/explanatoryNote"
)

# A date is the next quarter-end after the pinned 2026Q3 release; the
# caller passes --stale-after explicitly. Default below is only a fallback.
DEFAULT_STALE_AFTER = "2026-12-31"


def local_name(iri: str) -> str:
    """Last segment of an IRI, e.g. .../FormalOrganizations/Employee -> Employee.

    Handles fragment IRIs too: .../XMLSchema#minExclusive -> minExclusive.
    """
    return iri.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def slug(local: str) -> str:
    """Stable lowercase file stem: Employee -> employee."""
    stem = re.sub(r"(?<!^)(?=[A-Z])", "-", local).lower()
    return re.sub(r"[^a-z0-9-]+", "-", stem).strip("-")


def first_sentence(text: str) -> str:
    """First sentence of a definition, for the one-sentence description."""
    text = " ".join(text.split())
    match = re.match(r"^(.*?[.!?])(\s|$)", text)
    return (match.group(1) if match else text).strip()


def sha256_file(path: Path) -> str:
    """SHA-256 hex digest of a file (provenance recording)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_revision(directory: Path) -> str | None:
    """Actual git HEAD of the source checkout, or None when unavailable.

    Follows the owl2okf provenance pattern (compiler.py in the
    spomytkin/fibo-okf fork): record the real revision of the source
    tree, never an assumed one. Failures are silent -- the caller falls
    back to the explicit --release-commit value.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def git_remote_url(directory: Path) -> str | None:
    """Remote origin URL of the source checkout, or None when unavailable."""
    try:
        result = subprocess.run(
            ["git", "-C", str(directory), "config", "--get", "remote.origin.url"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def quarter_label(date_str: str) -> str:
    """Quarter label for a YYYY-MM-DD date, e.g. 2026-12-31 -> 2026Q4."""
    year, month, _day = date_str.split("-", 2)
    quarter = (int(month) - 1) // 3 + 1
    return f"{year}Q{quarter}"


def yaml_quote(value: str) -> str:
    """Double-quoted YAML scalar, escaping backslash and double quote."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def yaml_str_list(items: list[str], indent: int = 2) -> list[str]:
    pad = " " * indent
    return [pad + "- " + yaml_quote(item) for item in items]


def yaml_key_list(key: str, items: list[str]) -> list[str]:
    """Render a YAML key with a list value; empty lists stay inline."""
    if not items:
        return [f"{key}: []"]
    return [f"{key}:"] + yaml_str_list(items)


# Recursion guard for class-expression rendering: FIBO nesting is shallow
# (a restriction inside a union inside a restriction); anything deeper is
# rendered as an ellipsis placeholder instead of recursing forever on a
# cyclic or pathological graph.
MAX_EXPRESSION_DEPTH = 10

# Datatype facet predicates -> Manchester-style symbols.
FACET_SYMBOLS = {
    "minExclusive": ">",
    "maxExclusive": "<",
    "minInclusive": ">=",
    "maxInclusive": "<=",
    "length": "length",
    "minLength": "minLength",
    "maxLength": "maxLength",
    "pattern": "pattern",
    "langRange": "langRange",
}


def render_literal(literal: Literal) -> str:
    """Deterministic literal rendering, e.g. '"true"^^boolean', '"x"@en'."""
    quoted = json.dumps(str(literal), ensure_ascii=False)
    if literal.language:
        return f"{quoted}@{literal.language}"
    if literal.datatype and str(literal.datatype) not in (
        str(XSD.string),
        str(RDF.langString),
    ):
        return f"{quoted}^^{local_name(str(literal.datatype))}"
    return quoted


def rdf_list(graph: Graph, node) -> list | None:
    """Walk an rdf:first/rdf:rest list; None when malformed or cyclic."""
    items: list = []
    seen: set = set()
    current = node
    while current != RDF.nil:
        if current in seen:
            return None
        seen.add(current)
        first = list(graph.objects(current, RDF.first))
        rest = list(graph.objects(current, RDF.rest))
        if len(first) != 1 or len(rest) != 1:
            return None
        items.append(first[0])
        current = rest[0]
    return items


def render_class_expression(
    graph: Graph,
    node,
    fillers: set[str] | None = None,
    depth: int = 0,
    seen: frozenset = frozenset(),
) -> str | None:
    """Render a class expression structurally; never a blank-node id.

    Named classes render as their local name (and are recorded in
    ``fillers`` as full IRIs when a collector is passed). Anonymous
    expressions -- restrictions, unionOf / intersectionOf / complementOf /
    oneOf, datatype restrictions -- render recursively in a
    Manchester-like syntax, e.g. ``(isPlayedBy some LegalEntity)`` or
    ``(Lender or Servicer)``. Returns None for a construct this renderer
    does not understand, so the consistency check fails loudly instead
    of emitting an opaque id.
    """
    if isinstance(node, URIRef):
        if fillers is not None:
            fillers.add(str(node))
        return local_name(str(node))
    if isinstance(node, Literal):
        return render_literal(node)
    if not isinstance(node, BNode):
        return None
    if node in seen or depth > MAX_EXPRESSION_DEPTH:
        return "(...)"
    seen_before = seen
    seen = seen | {node}

    for predicate, joiner in (
        (OWL.unionOf, " or "),
        (OWL.intersectionOf, " and "),
    ):
        lists = list(graph.objects(node, predicate))
        if lists:
            rendered: list[str] = []
            for list_node in lists:
                members = rdf_list(graph, list_node)
                if not members:
                    return None
                for member in members:
                    text = render_class_expression(
                        graph, member, fillers, depth + 1, seen
                    )
                    if text is None:
                        return None
                    rendered.append(text)
            return "(" + joiner.join(sorted(set(rendered))) + ")"

    complements = list(graph.objects(node, OWL.complementOf))
    if complements:
        rendered = []
        for target in complements:
            text = render_class_expression(graph, target, fillers, depth + 1, seen)
            if text is None:
                return None
            rendered.append(f"(not {text})")
        return " and ".join(sorted(set(rendered)))

    enumerations = list(graph.objects(node, OWL.oneOf))
    if enumerations:
        rendered = []
        for list_node in enumerations:
            members = rdf_list(graph, list_node)
            if not members:
                return None
            for member in members:
                text = render_class_expression(
                    graph, member, fillers, depth + 1, seen
                )
                if text is None:
                    return None
                rendered.append(text)
        return "{" + ", ".join(sorted(set(rendered))) + "}"

    datatypes = list(graph.objects(node, OWL.onDatatype))
    if datatypes:
        datatype = local_name(str(sorted(datatypes, key=str)[0]))
        facets: list[str] = []
        for list_node in graph.objects(node, OWL.withRestrictions):
            items = rdf_list(graph, list_node)
            if items is None:
                return None
            for item in items:
                for predicate, value in graph.predicate_objects(item):
                    symbol = FACET_SYMBOLS.get(local_name(str(predicate)))
                    if symbol is None:
                        return None
                    rendered_value = (
                        render_literal(value)
                        if isinstance(value, Literal)
                        and symbol in ("pattern", "langRange")
                        else str(value)
                    )
                    facets.append(f"{symbol} {rendered_value}")
        if facets:
            return f"{datatype}[{', '.join(sorted(set(facets)))}]"
        return datatype

    if list(graph.objects(node, OWL.onProperty)):
        # render_restriction adds the node to `seen` itself; pass the
        # pre-add set so it does not mistake itself for a cycle.
        return render_restriction(graph, node, fillers, depth, seen_before)
    return None


def render_restriction(
    graph: Graph,
    restriction,
    fillers: set[str] | None = None,
    depth: int = 0,
    seen: frozenset = frozenset(),
) -> str | None:
    """Render an owl:Restriction structurally, e.g. 'isEmployedIn some Employment'.

    Fillers render recursively via render_class_expression, so a nested
    blank-node filler becomes ``hasBorrower some (isPlayedBy some
    LegalEntity)`` rather than an opaque blank-node id. Handles
    someValuesFrom / allValuesFrom / hasValue / hasSelf, qualified
    cardinality (onClass / onDataRange) and unqualified cardinality.
    Named fillers are recorded in ``fillers`` as full IRIs (datatype
    targets of onDataRange excepted -- they are not concepts). Multiple
    constructs on one restriction node all render, joined with ``and``,
    in a fixed order; every multi-valued choice is sorted, so the
    output is deterministic. Returns None when the node has no
    owl:onProperty or a filler construct is not understood.
    """
    if restriction in seen or depth > MAX_EXPRESSION_DEPTH:
        return "(...)"
    seen = seen | {restriction}
    prop_nodes = list(graph.objects(restriction, OWL.onProperty))
    if not prop_nodes:
        return None
    props: list[str] = []
    for prop_node in prop_nodes:
        if isinstance(prop_node, URIRef):
            props.append(local_name(str(prop_node)))
        elif isinstance(prop_node, BNode):
            inverses = [
                local_name(str(o))
                for o in graph.objects(prop_node, OWL.inverseOf)
                if isinstance(o, URIRef)
            ]
            if not inverses:
                return None
            props.extend(f"inverse({name})" for name in sorted(set(inverses)))
        else:
            return None

    def render_fillers(predicate, collect: bool = True) -> list[str] | None:
        rendered = []
        for filler in graph.objects(restriction, predicate):
            text = render_class_expression(
                graph,
                filler,
                fillers if collect else None,
                depth + 1,
                seen,
            )
            if text is None:
                return None
            if isinstance(filler, BNode) and list(
                graph.objects(filler, OWL.onProperty)
            ):
                # A restriction in filler position parenthesises, e.g.
                # hasBorrower some (isPlayedBy some LegalEntity).
                text = f"({text})"
            rendered.append(text)
        return sorted(set(rendered))

    clauses: list[str] = []
    for prop in sorted(set(props)):
        prop_clause_start = len(clauses)
        for predicate, word in (
            (OWL.someValuesFrom, "some"),
            (OWL.allValuesFrom, "only"),
        ):
            rendered = render_fillers(predicate)
            if rendered is None:
                return None
            clauses.extend(f"{prop} {word} {text}" for text in rendered)

        values = render_fillers(OWL.hasValue)
        if values is None:
            return None
        clauses.extend(f"{prop} value {text}" for text in values)

        if any(
            str(value).lower() in ("true", "1")
            for value in graph.objects(restriction, OWL.hasSelf)
        ):
            clauses.append(f"{prop} Self")

        # Qualified cardinality targets: onClass fillers are concepts
        # (record their IRIs); onDataRange targets are datatypes (do not).
        targets: list[str] = []
        for predicate, collect in ((OWL.onClass, True), (OWL.onDataRange, False)):
            rendered = render_fillers(predicate, collect=collect)
            if rendered is None:
                return None
            targets.extend(rendered)
        targets = sorted(set(targets))

        cardinality_clauses: list[str] = []
        for predicate, word in (
            (OWL.qualifiedCardinality, "exactly"),
            (OWL.minQualifiedCardinality, "min"),
            (OWL.maxQualifiedCardinality, "max"),
        ):
            for card in sorted({str(c) for c in graph.objects(restriction, predicate)}):
                if targets:
                    cardinality_clauses.extend(
                        f"{prop} {word} {card} {target}" for target in targets
                    )
                else:
                    cardinality_clauses.append(f"{prop} {word} {card}")
        for predicate, word in (
            (OWL.cardinality, "exactly"),
            (OWL.minCardinality, "min"),
            (OWL.maxCardinality, "max"),
        ):
            for card in sorted({str(c) for c in graph.objects(restriction, predicate)}):
                cardinality_clauses.append(f"{prop} {word} {card}")
        clauses.extend(sorted(set(cardinality_clauses)))

        if len(clauses) == prop_clause_start:
            # No recognised construct: fall back to the bare target, then
            # to the property name alone (previous behaviour).
            if targets:
                clauses.extend(f"{prop} {target}" for target in targets)
            else:
                clauses.append(prop)
    return " and ".join(clauses)

def parse_module(module_dir: Path) -> tuple[Graph, list[Path]]:
    """Parse every .rdf file in the module dir into one graph."""
    rdf_files = sorted(module_dir.glob("*.rdf"))
    if not rdf_files:
        sys.exit(f"fibo_to_okf.py: no .rdf files in {module_dir}")
    graph = Graph()
    for path in rdf_files:
        graph.parse(path, format="xml")
    return graph, rdf_files


def module_namespace(graph: Graph) -> str:
    """The module's own namespace: the owl:Ontology subject IRI + '/'."""
    ontologies = list(graph.subjects(RDF.type, OWL.Ontology))
    if not ontologies:
        sys.exit("fibo_to_okf.py: no owl:Ontology subject found in module files")
    return str(ontologies[0]).rstrip("/") + "/"


def pick_literal(graph: Graph, subject, predicate) -> str | None:
    """Prefer an English literal, else any literal, for label/definition."""
    literals = [o for o in graph.objects(subject, predicate) if isinstance(o, Literal)]
    if not literals:
        return None
    for lit in literals:
        if lit.language == "en":
            return str(lit)
    return str(literals[0])


# Bundle-root filenames reserved by the OKF spec: index.md is the bundle
# manifest (§8) and log.md the bundle log (§9). A class whose slug lands
# on one of these stems (FND's Index class, a future Log class) would be
# written first and then silently overwritten by the manifest/log, so
# such concepts get a "-concept" suffix instead: index-concept.md.
RESERVED_STEMS = frozenset({"index", "log"})


def concept_filename(local: str) -> str:
    stem = slug(local)  # slug() lowercases, so this check is case-insensitive
    if stem in RESERVED_STEMS:
        stem += "-concept"
    return stem + ".md"


def render_concept(
    *,
    iri: str,
    label: str,
    definition: str,
    scope_note: str | None,
    explanatory_note: str | None,
    parents: list[str],
    restrictions: list[str],
    subclass_expressions: list[str],
    filler_iris: list[str],
    imports: list[str],
    in_bundle: dict[str, str],
    release: str,
    release_commit: str | None,
    stale_after: str,
    generated_at: str,
    compiler_version: str,
    module_iri: str,
    domain: str,
    module_name: str,
    module_label: str,
) -> str:
    """Render one OKF concept file (frontmatter + body)."""
    lines: list[str] = ["---"]
    lines.append('type: "Ontology Class"')
    lines.append(f"title: {yaml_quote(label)}")
    lines.append(f"description: {yaml_quote(first_sentence(definition))}")
    lines.append(f"resource: {yaml_quote(iri)}")
    lines.append("tags:")
    lines.extend(yaml_str_list(["fibo", domain.lower(), module_name.lower()]))
    lines.append("sources:")
    lines.append(f"  - id: {yaml_quote('fibo-' + release.lower())}")
    lines.append(f"    resource: {yaml_quote(module_iri)}")
    lines.append(
        "    title: " + yaml_quote(f"FIBO {module_label} ({release})")
    )
    lines.append(f"generated:")
    lines.append(f"  by: {yaml_quote(f'{COMPILER_NAME}/{compiler_version}')}")
    lines.append(f"  at: {yaml_quote(generated_at)}")
    lines.append("verified:")
    lines.append("  - by: process:owl-consistency-check")
    lines.append(f"    at: {yaml_quote(generated_at)}")
    lines.append("status: stable")
    lines.append(f"stale_after: {yaml_quote(stale_after)}")
    # OKF 0.3: okf_version belongs only in the bundle-root index (§8.1);
    # per-concept okf_version would be flagged as an unprefixed extension
    # key (upstream validate.py I203). The release is an x- extension key.
    lines.append(f"x-fibo-release: {yaml_quote(release)}")
    if release_commit:
        lines.append(f"x-fibo-release-commit: {yaml_quote(release_commit)}")
    lines.append("x-fibo-mapping-state: exact")
    lines.extend(yaml_key_list("x-fibo-subclass-of", parents))
    lines.extend(yaml_key_list("x-fibo-restrictions", restrictions))
    # Emitted only when non-empty, to keep files without anonymous
    # expressions byte-identical to earlier compiler output.
    if subclass_expressions:
        lines.extend(
            yaml_key_list("x-fibo-subclass-expressions", subclass_expressions)
        )
    if filler_iris:
        lines.extend(yaml_key_list("x-fibo-filler-iris", filler_iris))
    lines.extend(yaml_key_list("x-fibo-imports", imports))
    lines.append("---")
    lines.append("")
    lines.append(definition.strip())
    if scope_note:
        lines.append("")
        lines.append(scope_note.strip())
    if explanatory_note:
        lines.append("")
        lines.append(explanatory_note.strip())
    lines.append("")
    lines.append("## FIBO relations")
    lines.append("")
    if parents:
        lines.append("Subclass of:")
        lines.append("")
        for parent in parents:
            parent_local = local_name(parent)
            if parent in in_bundle:
                lines.append(f"- [{parent_local}]({in_bundle[parent]})")
            else:
                lines.append(f"- [{parent}]({parent})")
        lines.append("")
    if restrictions:
        lines.append("Restrictions:")
        lines.append("")
        for restriction in restrictions:
            lines.append(f"- {restriction}")
        lines.append("")
    if subclass_expressions:
        lines.append("Subclass expressions:")
        lines.append("")
        for expression in subclass_expressions:
            lines.append(f"- {expression}")
        lines.append("")
    # In-bundle classes named as expression fillers get relative links,
    # so the bundle graph connects the employment cluster. Matched by
    # filler IRI exactly, not by name appearing in the rendered text.
    related = sorted(
        target_iri
        for target_iri in filler_iris
        if target_iri != iri and target_iri in in_bundle
    )
    if related:
        lines.append("Related concepts in this bundle:")
        lines.append("")
        for target_iri in related:
            lines.append(f"- [{local_name(target_iri)}]({in_bundle[target_iri]})")
        lines.append("")
    typed_fields = ["x-fibo-subclass-of", "x-fibo-restrictions"]
    if subclass_expressions:
        typed_fields.append("x-fibo-subclass-expressions")
    if filler_iris:
        typed_fields.append("x-fibo-filler-iris")
    lines.append(
        "Typed relations are also carried in the frontmatter ("
        + ", ".join(f"`{field}`" for field in typed_fields)
        + "); the links above are the human-readable graph."
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile one FIBO module to an OKF bundle.")
    parser.add_argument("--fibo-dir", required=True, help="FIBO checkout at the pinned release")
    parser.add_argument("--domain", default="FND", help="FIBO domain directory, e.g. FND (default %(default)s)")
    parser.add_argument("--module", required=True, help="module directory name, e.g. Organizations")
    parser.add_argument("--out", required=True, help="output bundle directory")
    parser.add_argument("--release", required=True, help="pinned FIBO release, e.g. 2026Q3")
    parser.add_argument("--release-commit", default=None,
                        help="pinned release commit hash (default: actual git HEAD of --fibo-dir)")
    parser.add_argument("--stale-after", default=DEFAULT_STALE_AFTER,
                        help="stale_after date, default %(default)s (next quarter-end)")
    parser.add_argument("--compiler-version", default="0.2.0", help="compiler version")
    parser.add_argument("--generated-at", default=None,
                        help="RFC 3339 timestamp for generated.at/verified[].at (default: now, UTC)")
    args = parser.parse_args(argv)

    fibo_dir = Path(args.fibo_dir)
    module_dir = fibo_dir / args.domain / args.module
    if not module_dir.is_dir():
        print(f"fibo_to_okf.py: module directory not found: {module_dir}", file=sys.stderr)
        return 2

    generated_at = args.generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_date = generated_at[:10]

    graph, rdf_files = parse_module(module_dir)
    namespace = module_namespace(graph)
    module_iri = namespace.rstrip("/")
    ontology_name = local_name(module_iri)
    module_label = f"{args.domain} {args.module} — {ontology_name}"
    module_path = f"{args.domain}/{args.module}/{ontology_name}"

    # Provenance (owl2okf pattern): the actual git revision of the source
    # checkout and per-file SHA-256 hashes, recorded in provenance.json.
    # --release-commit overrides the discovered revision.
    release_commit = args.release_commit or git_revision(fibo_dir)
    source_repo = git_remote_url(fibo_dir)
    source_hashes = {path.name: sha256_file(path) for path in rdf_files}
    script_sha256 = sha256_file(Path(__file__).resolve())

    imports = sorted({str(o) for o in graph.objects(None, OWL.imports)})

    # --- OWL consistency check (what `verified: process:owl-consistency-check` covers) ---
    # No OWL reasoner is run. The check is: RDF/XML parses; every emitted
    # class has a label and a definition; every restriction and anonymous
    # subclass expression renders structurally; every subclass IRI is absolute.
    class_subjects = set(graph.subjects(RDF.type, OWL.Class))
    all_classes = sorted(str(s) for s in class_subjects if isinstance(s, URIRef))
    # Anonymous owl:Class blocks (unionOf/intersectionOf expressions etc.)
    # are counted, never named: their blank-node ids are random per parse
    # and must not leak into emitted files.
    anonymous_class_blocks = sum(
        1 for s in class_subjects if isinstance(s, BNode)
    )
    own_classes = [c for c in all_classes if c.startswith(namespace)]
    external_classes = [c for c in all_classes if not c.startswith(namespace)]
    problems: list[str] = []
    classes: dict[str, dict] = {}
    for iri in own_classes:
        subject = URIRef(iri)
        label = pick_literal(graph, subject, RDFS.label)
        definition = pick_literal(graph, subject, SKOS.definition) or pick_literal(
            graph, subject, RDFS.comment
        )
        if not label:
            problems.append(f"{iri}: no rdfs:label")
        if not definition:
            problems.append(f"{iri}: no skos:definition or rdfs:comment")
        parents: list[str] = []
        restrictions: list[str] = []
        subclass_expressions: list[str] = []
        filler_iris: set[str] = set()
        for parent in graph.objects(subject, RDFS.subClassOf):
            if isinstance(parent, URIRef):
                parents.append(str(parent))
                if not str(parent).startswith(("http://", "https://")):
                    problems.append(f"{iri}: non-absolute subclass IRI {parent}")
            elif list(graph.objects(parent, OWL.onProperty)):
                # blank node: an owl:Restriction
                rendered = render_restriction(graph, parent, filler_iris)
                if rendered is None:
                    problems.append(
                        f"{iri}: restriction with unsupported filler construct"
                    )
                else:
                    restrictions.append(rendered)
            else:
                # blank node: an anonymous class expression (unionOf,
                # intersectionOf, complementOf, oneOf, datatype, ...)
                rendered = render_class_expression(graph, parent, filler_iris)
                if rendered is None:
                    problems.append(
                        f"{iri}: unsupported anonymous subclass expression"
                    )
                else:
                    subclass_expressions.append(rendered)
        classes[iri] = {
            "label": label or local_name(iri),
            "definition": definition or "",
            "scope_note": pick_literal(graph, subject, SKOS.scopeNote),
            "explanatory_note": pick_literal(graph, subject, EXPLANATORY_NOTE),
            "parents": sorted(set(parents)),
            "restrictions": sorted(set(restrictions)),
            "subclass_expressions": sorted(set(subclass_expressions)),
            "filler_iris": sorted(filler_iris),
        }
    if problems:
        print("fibo_to_okf.py: OWL consistency check FAILED:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    in_bundle = {iri: concept_filename(local_name(iri)) for iri in own_classes}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    for iri in own_classes:
        data = classes[iri]
        text = render_concept(
            iri=iri,
            label=data["label"],
            definition=data["definition"],
            scope_note=data["scope_note"],
            explanatory_note=data["explanatory_note"],
            parents=data["parents"],
            restrictions=data["restrictions"],
            subclass_expressions=data["subclass_expressions"],
            filler_iris=data["filler_iris"],
            imports=imports,
            in_bundle=in_bundle,
            release=args.release,
            release_commit=release_commit,
            stale_after=args.stale_after,
            generated_at=generated_at,
            compiler_version=args.compiler_version,
            module_iri=module_iri,
            domain=args.domain,
            module_name=args.module,
            module_label=module_label,
        )
        (out_dir / in_bundle[iri]).write_text(text, encoding="utf-8")

    # Provenance manifest (machine-readable): source repo URL + commit SHA,
    # per-file source hashes, compiler version + script digest (the mapping
    # rules live in this script, so its hash is the mapping digest), and
    # dependency versions -- the owl2okf provenance pattern, adapted here.
    manifest = {
        "bundle_format": "OKF",
        "okf_version": "0.3",
        "bundle_name": out_dir.name,
        "source": {
            "fibo_release": args.release,
            "source_repo": source_repo,
            "git_revision": release_commit,
            "module": module_path,
            "module_iri": module_iri,
            "imports": imports,
            "source_files": [
                {"path": path.name, "sha256": source_hashes[path.name], "format": "RDF/XML"}
                for path in rdf_files
            ],
        },
        "compiler": {
            "name": COMPILER_NAME,
            "version": args.compiler_version,
            "script_sha256": script_sha256,
            "python_version": platform.python_version(),
            "dependencies": {"rdflib": rdflib.__version__},
        },
        "statistics": {
            "triples": len(graph),
            "entities_projected": len(own_classes),
            "entities_skipped_external": len(external_classes),
            "anonymous_class_blocks": anonymous_class_blocks,
        },
        "generated_at": generated_at,
        "stale_after": args.stale_after,
    }
    (out_dir / "provenance.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    # Bundle-root index.md (frontmatter allowed here, section 8.1).
    # OKF 0.3: only okf_version/title/description/license plus x- keys;
    # the release goes in x-fibo-release, not a bare fibo_release.
    index_lines = [
        "---",
        'okf_version: "0.3"',
        f"title: {yaml_quote(f'FIBO {module_label}')}",
        "description: "
        + yaml_quote(
            f"FIBO {module_label} module compiled from OWL to OKF: "
            "classes, subclass relations and restrictions."
        ),
        'license: "MIT"',
        f"x-fibo-release: {yaml_quote(args.release)}",
    ]
    if release_commit:
        index_lines.append(f"x-fibo-release-commit: {yaml_quote(release_commit)}")
    index_lines += [
        f"x-fibo-release-tag: {yaml_quote('master_' + args.release)}",
        f"x-fibo-module: {yaml_quote(module_path)}",
        f"x-fibo-source-files: {yaml_quote(', '.join(p.name for p in rdf_files))}",
        f"stale_after: {yaml_quote(args.stale_after)}",
        "---",
        "",
        f"# FIBO {module_label}",
        "",
        "An OKF v0.3 bundle compiled from the Financial Industry Business "
        f"Ontology (FIBO), {args.domain} / {args.module} module, "
        f"{ontology_name} ontology.",
        "",
        f"- Pinned FIBO release: **{args.release}** "
        f"(tag `master_{args.release}`"
        + (f", commit `{release_commit}`" if release_commit else "")
        + ").",
        "- `stale_after` is the next quarterly FIBO release "
        f"({args.stale_after}, quarter-end {quarter_label(args.stale_after)}) "
        "— assumption: FIBO publishes Production releases at quarter-end, "
        "so the next release after "
        f"{args.release} lands at the end of "
        f"{quarter_label(args.stale_after)}. Re-run the compiler "
        "against the new release when it ships.",
        "- One concept file per class defined in the module "
        f"({len(own_classes)} classes). Classes defined elsewhere that the "
        "module files only annotate with restrictions "
        f"({len(external_classes)}: "
        + ", ".join(local_name(c) for c in external_classes)
        + ") are NOT emitted as concepts; they belong to OMG Commons, not "
        "to this module. Anonymous class expressions "
        f"({anonymous_class_blocks} blocks) render structurally inside "
        "the concepts that use them.",
        "- `owl:imports` are recorded in each concept as `x-fibo-imports` "
        "and are not resolved — the compiler does not walk the whole FIBO "
        "tree.",
        "- No human steward has verified this bundle; trust tier is "
        "machine-confirmed via `process:owl-consistency-check` (parse + "
        "label/definition/restriction checks, no OWL reasoner run).",
        "",
        "## Concepts",
        "",
    ]
    for iri in own_classes:
        index_lines.append(f"- [{classes[iri]['label']}]({in_bundle[iri]})")
    index_lines.append("")
    (out_dir / "index.md").write_text("\n".join(index_lines), encoding="utf-8")

    # log.md: no frontmatter; newest date first (section 9).
    log_lines = [
        f"## {run_date}",
        "",
        f"Compiled {module_path} from FIBO release "
        f"{args.release} (tag `master_{args.release}`"
        + (f", commit `{release_commit}`" if release_commit else "")
        + f") with {COMPILER_NAME}/{args.compiler_version}.",
        "",
        f"- Source files: {', '.join(str(p.name) for p in rdf_files)} "
        f"({len(graph)} triples parsed).",
        "- Source SHA-256: "
        + ", ".join(f"{name} {digest[:10]}" for name, digest in sorted(source_hashes.items()))
        + ".",
        f"- Concepts emitted: {len(own_classes)} "
        f"({', '.join(in_bundle[iri] for iri in own_classes)}).",
        f"- owl:Class blocks not emitted (defined outside this module, "
        f"restriction-only here): {len(external_classes)} "
        f"({', '.join(external_classes)}); anonymous class-expression "
        f"blocks rendered structurally in place: {anonymous_class_blocks}.",
        f"- owl:imports recorded, not resolved: {len(imports)}.",
        "- OWL consistency check passed: RDF/XML parsed; every emitted "
        "class has a label and a definition; every restriction and "
        "anonymous subclass expression rendered structurally (no "
        "blank-node ids); every subclass IRI is absolute. No OWL "
        "reasoner was run and no SHACL validation was run.",
        "- No human verification recorded: no ontology steward confirmed "
        "this output.",
        "- Provenance manifest: provenance.json (source repo + revision, "
        "source file hashes, compiler version + script digest, dependency "
        "versions).",
        "",
    ]
    (out_dir / "log.md").write_text("\n".join(log_lines), encoding="utf-8")

    print(f"fibo_to_okf.py: parsed {len(rdf_files)} file(s), {len(graph)} triples")
    print(f"fibo_to_okf.py: emitted {len(own_classes)} concepts to {out_dir}")
    print(f"fibo_to_okf.py: skipped {len(external_classes)} external restriction-only class(es)")
    print(f"fibo_to_okf.py: OWL consistency check passed ({len(own_classes)} classes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
