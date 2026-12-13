#!/usr/bin/env python3
"""Tests for fibo_to_okf.py (OKF 0.3 emission + provenance manifest).

Run:  python3 -m unittest discover -s tests -v
Needs: rdflib, PyYAML, and a FIBO checkout at the pinned release
($FIBO_DIR, defaulting to the local 2026Q3 worktree). Tests that need the
worktree are skipped when it is absent, so the suite stays runnable
anywhere; the 0.3 frontmatter assertions only run with real FIBO input.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPILER = REPO_ROOT / "converter" / "fibo_to_okf.py"
VALIDATE_PY = REPO_ROOT / "skills" / "okf-generate" / "scripts" / "validate.py"
FIBO_DIR = Path(os.environ.get(
    "FIBO_DIR",
    str(Path.home() / "workspace" / "goals" / "grow-okf-runtime-adoption"
        / "hidden_files" / "fibo-2026q3"),
))
GENERATED_AT = "2026-11-28T20:58:58Z"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path}: missing frontmatter"
    end = text.find("\n---\n", 4)
    assert end > 0, f"{path}: missing closing frontmatter delimiter"
    return yaml.safe_load(text[4:end])


class TestOrganizationsBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (FIBO_DIR / "FND" / "Organizations").is_dir():
            raise unittest.SkipTest(f"FIBO worktree not present: {FIBO_DIR}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "fibo-fnd-organizations"
        result = subprocess.run(
            [sys.executable, str(COMPILER),
             "--fibo-dir", str(FIBO_DIR), "--domain", "FND",
             "--module", "Organizations", "--out", str(cls.out),
             "--release", "2026Q3", "--stale-after", "2026-12-31",
             "--compiler-version", "0.2.0", "--generated-at", GENERATED_AT],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, f"compiler failed: {result.stdout}\n{result.stderr}"
        cls.concepts = sorted(p for p in cls.out.glob("*.md")
                              if p.name not in ("index.md", "log.md"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_four_concepts(self) -> None:
        self.assertEqual([p.name for p in self.concepts],
                         ["employee.md", "employer.md", "employment.md", "group.md"])

    def test_okf03_frontmatter_hygiene(self) -> None:
        """No per-concept okf_version; release only as x-fibo-release (I203)."""
        for path in self.concepts:
            meta = frontmatter(path)
            self.assertNotIn("okf_version", meta, f"{path.name}: okf_version is bundle-root only (§8.1)")
            self.assertNotIn("fibo_release", meta, f"{path.name}: use x-fibo-release")
            self.assertEqual(meta["x-fibo-release"], "2026Q3")
            self.assertEqual(meta["type"], "Ontology Class")
            self.assertTrue(meta["resource"].startswith("https://spec.edmcouncil.org/fibo/ontology/"))
            self.assertIn("description", meta)
            self.assertIn("generated", meta)
            self.assertIn("verified", meta)

    def test_trust_fields_current(self) -> None:
        """generated.at == verified[].at, so the verification is current (§5.3)."""
        for path in self.concepts:
            meta = frontmatter(path)
            self.assertEqual(meta["generated"]["by"], "fibo-okf-compiler/0.2.0")
            self.assertEqual(meta["generated"]["at"], GENERATED_AT)
            self.assertEqual(meta["verified"][0]["by"], "process:owl-consistency-check")
            self.assertEqual(meta["verified"][0]["at"], GENERATED_AT)
            self.assertEqual(meta["status"], "stable")
            self.assertEqual(meta["stale_after"], "2026-12-31")

    def test_root_index(self) -> None:
        meta = frontmatter(self.out / "index.md")
        self.assertEqual(meta["okf_version"], "0.3")
        self.assertIn("title", meta)
        self.assertIn("description", meta)
        self.assertEqual(meta["license"], "MIT")
        self.assertNotIn("fibo_release", meta)
        self.assertEqual(meta["x-fibo-release"], "2026Q3")
        self.assertEqual(meta["x-fibo-module"], "FND/Organizations/FormalOrganizations")

    def test_provenance_manifest(self) -> None:
        manifest = json.loads((self.out / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["okf_version"], "0.3")
        self.assertEqual(manifest["source"]["fibo_release"], "2026Q3")
        self.assertEqual(manifest["source"]["git_revision"],
                         "2d73435a4419b66b7c9f44cb9763e35fe8ac7890")
        self.assertEqual(manifest["compiler"]["version"], "0.2.0")
        self.assertEqual(manifest["compiler"]["script_sha256"], sha256_file(COMPILER))
        self.assertEqual(manifest["generated_at"], GENERATED_AT)
        for entry in manifest["source"]["source_files"]:
            actual = FIBO_DIR / "FND" / "Organizations" / entry["path"]
            self.assertEqual(entry["sha256"], sha256_file(actual),
                             f"hash mismatch for {entry['path']}")
        self.assertEqual(manifest["statistics"]["entities_projected"], 4)

    def test_upstream_validator_clean(self) -> None:
        result = subprocess.run(
            [sys.executable, str(VALIDATE_PY), str(self.out), "--json"],
            capture_output=True, text=True,
        )
        summary = json.loads(result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["warnings"], 0)
        self.assertEqual(summary["info"], 0, f"unexpected info findings: {result.stdout[:1000]}")


class TestConsistencyCheck(unittest.TestCase):
    def test_class_without_label_fails(self) -> None:
        rdf = """<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">
  <owl:Ontology rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule"/>
  <owl:Class rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule/NoLabel"/>
</rdf:RDF>
"""
        with tempfile.TemporaryDirectory() as tmp:
            fibo = Path(tmp) / "fibo"
            module = fibo / "FND" / "Test"
            module.mkdir(parents=True)
            (module / "TestModule.rdf").write_text(rdf, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(COMPILER),
                 "--fibo-dir", str(fibo), "--domain", "FND",
                 "--module", "Test", "--out", str(Path(tmp) / "out"),
                 "--release", "2026Q3", "--stale-after", "2026-12-31"],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("no rdfs:label", result.stderr)


class TestReservedFilenames(unittest.TestCase):
    """Classes named Index/Log must not collide with index.md/log.md.

    Regression test: FND's Index class slugged to index.md and was
    silently overwritten by the bundle manifest written after it.
    """

    RDF = """<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">
  <owl:Ontology rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule"/>
  <owl:Class rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule/Index">
    <rdfs:label>index</rdfs:label>
    <rdfs:comment>An index.</rdfs:comment>
  </owl:Class>
  <owl:Class rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule/Log">
    <rdfs:label>log</rdfs:label>
    <rdfs:comment>A log.</rdfs:comment>
  </owl:Class>
  <owl:Class rdf:about="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule/OrdinaryClass">
    <rdfs:label>ordinary class</rdfs:label>
    <rdfs:comment>An ordinary class.</rdfs:comment>
    <rdfs:subClassOf rdf:resource="https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule/Index"/>
  </owl:Class>
</rdf:RDF>
"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        fibo = Path(cls.tmp.name) / "fibo"
        module = fibo / "FND" / "Test"
        module.mkdir(parents=True)
        (module / "TestModule.rdf").write_text(cls.RDF, encoding="utf-8")
        cls.out = Path(cls.tmp.name) / "out"
        result = subprocess.run(
            [sys.executable, str(COMPILER),
             "--fibo-dir", str(fibo), "--domain", "FND",
             "--module", "Test", "--out", str(cls.out),
             "--release", "2026Q3", "--stale-after", "2026-12-31",
             "--generated-at", GENERATED_AT],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, f"compiler failed: {result.stdout}\n{result.stderr}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_reserved_stems_get_concept_suffix(self) -> None:
        names = sorted(p.name for p in self.out.glob("*.md"))
        self.assertEqual(names, ["index-concept.md", "index.md", "log-concept.md",
                                 "log.md", "ordinary-class.md"])

    def test_manifest_and_log_not_clobbered(self) -> None:
        meta = frontmatter(self.out / "index.md")
        self.assertEqual(meta["okf_version"], "0.3")
        self.assertIn("title", meta)
        self.assertTrue((self.out / "log.md").read_text(encoding="utf-8")
                        .startswith("## "))

    def test_index_concept_content(self) -> None:
        meta = frontmatter(self.out / "index-concept.md")
        self.assertEqual(meta["type"], "Ontology Class")
        self.assertTrue(meta["resource"].endswith("/TestModule/Index"))

    def test_links_use_new_filename(self) -> None:
        index_text = (self.out / "index.md").read_text(encoding="utf-8")
        self.assertIn("](index-concept.md)", index_text)
        self.assertIn("](log-concept.md)", index_text)
        ordinary = (self.out / "ordinary-class.md").read_text(encoding="utf-8")
        self.assertIn("[Index](index-concept.md)", ordinary)


class TestStructuralRestrictions(unittest.TestCase):
    """Restrictions render structurally; no blank-node ids in output.

    Regression coverage for opaque nondeterministic fillers such as
    ``hasBorrower some Nd95b212e...`` and for anonymous subclass
    expressions (unionOf) failing the consistency check outright.
    """

    NS = "https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule"
    EXT = "https://spec.edmcouncil.org/fibo/ontology/FND/Test/External"
    RDF = f"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:xsd="http://www.w3.org/2001/XMLSchema#">
  <owl:Ontology rdf:about="{NS}"/>
  <owl:Class rdf:about="{NS}/LoanAccount">
    <rdfs:label>loan account</rdfs:label>
    <rdfs:comment>A loan account.</rdfs:comment>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasBorrower"/>
        <owl:someValuesFrom>
          <owl:Restriction>
            <owl:onProperty rdf:resource="{EXT}/isPlayedBy"/>
            <owl:someValuesFrom rdf:resource="{EXT}/LegalEntity"/>
          </owl:Restriction>
        </owl:someValuesFrom>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/isProvidedBy"/>
        <owl:someValuesFrom>
          <owl:Class>
            <owl:unionOf rdf:parseType="Collection">
              <rdf:Description rdf:about="{EXT}/Lender"/>
              <rdf:Description rdf:about="{EXT}/Servicer"/>
            </owl:unionOf>
          </owl:Class>
        </owl:someValuesFrom>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasKind"/>
        <owl:someValuesFrom>
          <owl:Class>
            <owl:oneOf rdf:parseType="Collection">
              <rdf:Description rdf:about="{EXT}/KindB"/>
              <rdf:Description rdf:about="{EXT}/KindA"/>
            </owl:oneOf>
          </owl:Class>
        </owl:someValuesFrom>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasStatus"/>
        <owl:hasValue rdf:resource="{EXT}/ActiveStatus"/>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasFlag"/>
        <owl:hasValue rdf:datatype="http://www.w3.org/2001/XMLSchema#boolean">true</owl:hasValue>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasPart"/>
        <owl:onClass rdf:resource="{EXT}/Wheel"/>
        <owl:qualifiedCardinality rdf:datatype="http://www.w3.org/2001/XMLSchema#nonNegativeInteger">2</owl:qualifiedCardinality>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasCode"/>
        <owl:minCardinality rdf:datatype="http://www.w3.org/2001/XMLSchema#nonNegativeInteger">1</owl:minCardinality>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasTag"/>
        <owl:maxCardinality rdf:datatype="http://www.w3.org/2001/XMLSchema#nonNegativeInteger">3</owl:maxCardinality>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasId"/>
        <owl:cardinality rdf:datatype="http://www.w3.org/2001/XMLSchema#nonNegativeInteger">1</owl:cardinality>
      </owl:Restriction>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Restriction>
        <owl:onProperty rdf:resource="{EXT}/hasAmount"/>
        <owl:someValuesFrom>
          <rdfs:Datatype>
            <owl:onDatatype rdf:resource="http://www.w3.org/2001/XMLSchema#decimal"/>
            <owl:withRestrictions rdf:parseType="Collection">
              <rdf:Description>
                <xsd:minExclusive rdf:datatype="http://www.w3.org/2001/XMLSchema#decimal">1</xsd:minExclusive>
              </rdf:Description>
            </owl:withRestrictions>
          </rdfs:Datatype>
        </owl:someValuesFrom>
      </owl:Restriction>
    </rdfs:subClassOf>
  </owl:Class>
  <owl:Class rdf:about="{NS}/SecuredThing">
    <rdfs:label>secured thing</rdfs:label>
    <rdfs:comment>A secured thing.</rdfs:comment>
    <rdfs:subClassOf>
      <owl:Class>
        <owl:unionOf rdf:parseType="Collection">
          <owl:Restriction>
            <owl:onProperty rdf:resource="{EXT}/comprises"/>
            <owl:someValuesFrom rdf:resource="{EXT}/SecurityAgreement"/>
          </owl:Restriction>
          <owl:Restriction>
            <owl:onProperty rdf:resource="{EXT}/comprises"/>
            <owl:someValuesFrom rdf:resource="{EXT}/Guaranty"/>
          </owl:Restriction>
        </owl:unionOf>
      </owl:Class>
    </rdfs:subClassOf>
  </owl:Class>
  <owl:Class rdf:about="{NS}/Combined">
    <rdfs:label>combined</rdfs:label>
    <rdfs:comment>A combined thing.</rdfs:comment>
    <rdfs:subClassOf>
      <owl:Class>
        <owl:intersectionOf rdf:parseType="Collection">
          <rdf:Description rdf:about="{NS}/LoanAccount"/>
          <owl:Restriction>
            <owl:onProperty rdf:resource="{EXT}/hasPart"/>
            <owl:someValuesFrom rdf:resource="{EXT}/Wheel"/>
          </owl:Restriction>
        </owl:intersectionOf>
      </owl:Class>
    </rdfs:subClassOf>
    <rdfs:subClassOf>
      <owl:Class>
        <owl:complementOf rdf:resource="{NS}/LoanAccount"/>
      </owl:Class>
    </rdfs:subClassOf>
  </owl:Class>
</rdf:RDF>
"""

    def compile_bundle(self, root: Path) -> Path:
        fibo = root / "fibo"
        module = fibo / "FND" / "Test"
        module.mkdir(parents=True)
        (module / "TestModule.rdf").write_text(self.RDF, encoding="utf-8")
        out = root / "out"
        result = subprocess.run(
            [sys.executable, str(COMPILER),
             "--fibo-dir", str(fibo), "--domain", "FND",
             "--module", "Test", "--out", str(out),
             "--release", "2026Q3", "--stale-after", "2026-12-31",
             "--generated-at", GENERATED_AT],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, (
            f"compiler failed: {result.stdout}\n{result.stderr}")
        return out

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = cls().compile_bundle(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_nested_and_union_fillers_render_structurally(self) -> None:
        meta = frontmatter(self.out / "loan-account.md")
        restrictions = meta["x-fibo-restrictions"]
        self.assertIn("hasBorrower some (isPlayedBy some LegalEntity)",
                      restrictions)
        self.assertIn("isProvidedBy some (Lender or Servicer)", restrictions)
        self.assertIn("hasKind some {KindA, KindB}", restrictions)

    def test_has_value_and_cardinality(self) -> None:
        meta = frontmatter(self.out / "loan-account.md")
        restrictions = meta["x-fibo-restrictions"]
        self.assertIn("hasStatus value ActiveStatus", restrictions)
        self.assertIn('hasFlag value "true"^^boolean', restrictions)
        self.assertIn("hasPart exactly 2 Wheel", restrictions)
        self.assertIn("hasCode min 1", restrictions)
        self.assertIn("hasTag max 3", restrictions)
        self.assertIn("hasId exactly 1", restrictions)
        self.assertIn("hasAmount some decimal[> 1]", restrictions)

    def test_filler_iris_recorded(self) -> None:
        meta = frontmatter(self.out / "loan-account.md")
        fillers = meta["x-fibo-filler-iris"]
        for name in ("LegalEntity", "Lender", "Servicer", "Wheel",
                     "ActiveStatus", "KindA", "KindB"):
            self.assertIn(f"{self.EXT}/{name}", fillers)
        # Datatype targets are not concepts and stay out of the field.
        self.assertNotIn("http://www.w3.org/2001/XMLSchema#decimal", fillers)

    def test_anonymous_subclass_expressions(self) -> None:
        meta = frontmatter(self.out / "secured-thing.md")
        self.assertEqual(
            meta["x-fibo-subclass-expressions"],
            ["(comprises some Guaranty or comprises some SecurityAgreement)"],
        )
        self.assertIn(f"{self.EXT}/Guaranty", meta["x-fibo-filler-iris"])
        combined = frontmatter(self.out / "combined.md")
        self.assertIn("(LoanAccount and hasPart some Wheel)",
                      combined["x-fibo-subclass-expressions"])
        self.assertIn("(not LoanAccount)",
                      combined["x-fibo-subclass-expressions"])

    def test_no_blank_node_ids_anywhere(self) -> None:
        import re
        pattern = re.compile(r"\bN[0-9a-f]{32}\b")
        for path in sorted(self.out.iterdir()):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(pattern.search(text),
                              f"{path.name} leaks a blank-node id")

    def test_deterministic_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out2 = self.compile_bundle(Path(tmp))
            names1 = sorted(p.name for p in self.out.iterdir())
            names2 = sorted(p.name for p in out2.iterdir())
            self.assertEqual(names1, names2)
            for name in names1:
                self.assertEqual((self.out / name).read_bytes(),
                                 (out2 / name).read_bytes(),
                                 f"{name} differs between builds")


class TestTieredEmission(unittest.TestCase):
    """--include-ungated: per-class tiers instead of all-or-nothing gate.

    Gate-failing classes are emitted unverified (no ``verified`` entry,
    reasons in ``x-fibo-gate``); ``--ungated-mode collateral`` emits
    only the well-annotated classes. Flag off keeps the old behaviour:
    the whole module fails.
    """

    NS = "https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule"
    RDF = f"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:xsd="http://www.w3.org/2001/XMLSchema#">
  <owl:Ontology rdf:about="{NS}"/>
  <owl:Class rdf:about="{NS}/GoodClass">
    <rdfs:label>good class</rdfs:label>
    <rdfs:comment>A good class.</rdfs:comment>
  </owl:Class>
  <owl:Class rdf:about="{NS}/NoDef">
    <rdfs:label>no def</rdfs:label>
    <rdfs:subClassOf rdf:resource="{NS}/GoodClass"/>
  </owl:Class>
  <owl:Class rdf:about="{NS}/OldThing">
    <owl:deprecated rdf:datatype="http://www.w3.org/2001/XMLSchema#boolean">true</owl:deprecated>
    <rdfs:subClassOf rdf:resource="{NS}/GoodClass"/>
  </owl:Class>
  <owl:Class rdf:about="{NS}/BadExpr">
    <rdfs:label>bad expr</rdfs:label>
    <rdfs:comment>A class with an unrenderable expression.</rdfs:comment>
    <rdfs:subClassOf>
      <owl:Class>
        <owl:disjointUnionOf rdf:parseType="Collection">
          <rdf:Description rdf:about="{NS}/GoodClass"/>
        </owl:disjointUnionOf>
      </owl:Class>
    </rdfs:subClassOf>
  </owl:Class>
  <owl:Class rdf:about="{NS}/UrnChild">
    <rdfs:label>urn child</rdfs:label>
    <rdfs:comment>A class with a non-http subclass IRI.</rdfs:comment>
    <rdfs:subClassOf rdf:resource="urn:example:Thing"/>
  </owl:Class>
  <owl:Class rdf:about="{NS}/Collide">
    <rdfs:label>collide upper</rdfs:label>
    <rdfs:comment>First of a slug-colliding pair.</rdfs:comment>
  </owl:Class>
  <owl:Class rdf:about="{NS}/collide">
    <rdfs:label>collide lower</rdfs:label>
    <rdfs:comment>Second of a slug-colliding pair.</rdfs:comment>
  </owl:Class>
</rdf:RDF>
"""
    CLEAN_RDF = f"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">
  <owl:Ontology rdf:about="{NS}"/>
  <owl:Class rdf:about="{NS}/GoodClass">
    <rdfs:label>good class</rdfs:label>
    <rdfs:comment>A good class.</rdfs:comment>
  </owl:Class>
</rdf:RDF>
"""

    def compile(self, root: Path, rdf: str, *extra: str):
        fibo = root / "fibo"
        module = fibo / "FND" / "Test"
        module.mkdir(parents=True)
        (module / "TestModule.rdf").write_text(rdf, encoding="utf-8")
        out = root / "out"
        result = subprocess.run(
            [sys.executable, str(COMPILER),
             "--fibo-dir", str(fibo), "--domain", "FND",
             "--module", "Test", "--out", str(out),
             "--release", "2026Q3", "--stale-after", "2026-12-31",
             "--generated-at", GENERATED_AT, *extra],
            capture_output=True, text=True,
        )
        return result, out

    def test_flag_off_still_fails_whole_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(Path(tmp), self.RDF)
            self.assertEqual(result.returncode, 1)
            self.assertIn("OWL consistency check FAILED", result.stderr)
            self.assertFalse(out.exists())

    def test_include_ungated_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(Path(tmp), self.RDF, "--include-ungated")
            self.assertEqual(result.returncode, 0,
                             f"{result.stdout}\n{result.stderr}")
            concepts = sorted(p.name for p in out.glob("*.md")
                              if p.name not in ("index.md", "log.md"))
            self.assertEqual(len(concepts), 7)

            good = frontmatter(out / "good-class.md")
            self.assertIn("verified", good)
            self.assertNotIn("x-fibo-gate", good)
            self.assertEqual(good["status"], "stable")

            nodef = frontmatter(out / "no-def.md")
            self.assertNotIn("verified", nodef)
            self.assertEqual(nodef["x-fibo-gate"], ["missing-definition"])
            self.assertEqual(nodef["status"], "stable")
            self.assertIn("no definition in the source ontology",
                          nodef["description"])
            body = (out / "no-def.md").read_text(encoding="utf-8")
            self.assertIn("No definition in the source ontology", body)
            self.assertIn("Unverified:", body)
            # Superclass chain stays traversable through unverified files.
            self.assertIn("[GoodClass](good-class.md)", body)

            old = frontmatter(out / "old-thing.md")
            self.assertNotIn("verified", old)
            self.assertEqual(old["x-fibo-gate"],
                             ["missing-definition", "missing-label"])
            self.assertEqual(old["status"], "deprecated")
            self.assertEqual(old["title"], "OldThing")

            bad = frontmatter(out / "bad-expr.md")
            self.assertEqual(bad["x-fibo-gate"], ["restriction-unrenderable"])
            self.assertNotIn("verified", bad)
            # A real definition stays the description even when unverified.
            self.assertEqual(
                bad["description"],
                "A class with an unrenderable expression.")

            urn = frontmatter(out / "urn-child.md")
            self.assertEqual(urn["x-fibo-gate"],
                             ["non-absolute-subclass-iri"])

            # Slug collision: both classes survive, one prefixed.
            self.assertIn("collide.md", concepts)
            self.assertIn("fnd-test-collide.md", concepts)
            resources = {frontmatter(out / name)["resource"]
                         for name in ("collide.md", "fnd-test-collide.md")}
            self.assertEqual(resources,
                             {f"{self.NS}/Collide", f"{self.NS}/collide"})

            index = (out / "index.md").read_text(encoding="utf-8")
            self.assertIn(
                "7 classes defined in the module: 3 machine-confirmed, "
                "4 unverified; 1 deprecated", index)
            log = (out / "log.md").read_text(encoding="utf-8")
            self.assertIn("3 machine-confirmed, 4 unverified, "
                          "1 deprecated, 0 gate-failing excluded", log)
            self.assertIn("Slug collisions disambiguated", log)

            manifest = json.loads(
                (out / "provenance.json").read_text(encoding="utf-8"))
            stats = manifest["statistics"]
            self.assertEqual(stats["entities_projected"], 7)
            self.assertEqual(stats["machine_confirmed"], 3)
            self.assertEqual(stats["unverified"], 4)
            self.assertEqual(stats["deprecated"], 1)
            self.assertEqual(stats["excluded_gate_failing"], 0)
            self.assertEqual(len(stats["slug_collisions"]), 1)

            result = subprocess.run(
                [sys.executable, str(VALIDATE_PY), str(out), "--json"],
                capture_output=True, text=True)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["errors"], 0, result.stdout)

    def test_include_ungated_collateral(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(
                Path(tmp), self.RDF,
                "--include-ungated", "--ungated-mode", "collateral")
            self.assertEqual(result.returncode, 0,
                             f"{result.stdout}\n{result.stderr}")
            concepts = sorted(p.name for p in out.glob("*.md")
                              if p.name not in ("index.md", "log.md"))
            # Only the well-annotated classes; failing ones excluded.
            self.assertEqual(
                concepts,
                ["collide.md", "fnd-test-collide.md", "good-class.md"])
            for name in concepts:
                meta = frontmatter(out / name)
                self.assertIn("verified", meta)
                self.assertNotIn("x-fibo-gate", meta)
            index = (out / "index.md").read_text(encoding="utf-8")
            self.assertIn(
                "7 classes defined in the module: 3 machine-confirmed, "
                "0 unverified, 4 gate-failing excluded; 0 deprecated",
                index)
            manifest = json.loads(
                (out / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["statistics"]["excluded_gate_failing"], 4)

    def test_flag_off_clean_module_unchanged_shape(self) -> None:
        """Flag-off output carries no tier markers; flag-on concepts match.

        Byte-identity against the pre-flag compiler was hash-verified
        on a real module during development (only provenance.json's
        script_sha256 differs, since it hashes the compiler itself);
        here the clean-module concept files must be identical with the
        flag on or off, and flag-off index/log/provenance must contain
        no tier counts.
        """
        with tempfile.TemporaryDirectory() as tmp:
            result, out_off = self.compile(Path(tmp) / "off", self.CLEAN_RDF)
            self.assertEqual(result.returncode, 0, result.stderr)
            result, out_on = self.compile(
                Path(tmp) / "on", self.CLEAN_RDF, "--include-ungated")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                (out_off / "good-class.md").read_bytes(),
                (out_on / "good-class.md").read_bytes())
            for name in ("index.md", "log.md", "provenance.json"):
                text = (out_off / name).read_text(encoding="utf-8")
                self.assertNotIn("machine-confirmed, ", text, name)
                self.assertNotIn("unverified", text, name)
                self.assertNotIn("x-fibo-gate", text, name)
            # Deterministic: a second flag-off build is byte-identical
            # (same output dir name, so provenance bundle_name matches).
            result, out_off2 = self.compile(Path(tmp) / "off2", self.CLEAN_RDF)
            self.assertEqual(result.returncode, 0, result.stderr)
            for path in sorted(out_off.iterdir()):
                if path.name == "provenance.json":
                    continue  # script_sha256 is stable, bundle_name same;
                    # kept out only to avoid coupling to manifest shape
                self.assertEqual(path.read_bytes(),
                                 (out_off2 / path.name).read_bytes(),
                                 path.name)



class TestPropertyConcepts(unittest.TestCase):
    """--include-properties: property concepts under properties/.

    Object/datatype properties defined in the module namespace become
    ``type: Ontology Property`` concepts with typed domain/range/
    subproperty/inverse frontmatter (empty list = not declared), no
    body links, and per-property tiering like classes (label +
    definition machine-confirmed, otherwise unverified with
    ``x-fibo-gate``; deprecated -> ``status: deprecated``). The
    subdirectory keeps property stems from colliding with class
    stems; collisions among properties get the domain/module prefix.
    Flag off emits no properties and leaves class output unchanged.
    """

    NS = "https://spec.edmcouncil.org/fibo/ontology/FND/Test/TestModule"
    EXT = "https://spec.edmcouncil.org/fibo/ontology/FND/Test/External"
    RDF = f"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:xsd="http://www.w3.org/2001/XMLSchema#">
  <owl:Ontology rdf:about="{NS}"/>
  <owl:Class rdf:about="{NS}/GoodClass">
    <rdfs:label>good class</rdfs:label>
    <rdfs:comment>A good class.</rdfs:comment>
  </owl:Class>
  <owl:Class rdf:about="{NS}/Widget">
    <rdfs:label>widget</rdfs:label>
    <rdfs:comment>A widget.</rdfs:comment>
  </owl:Class>
  <owl:ObjectProperty rdf:about="{NS}/hasWidget">
    <rdf:type rdf:resource="http://www.w3.org/2002/07/owl#FunctionalProperty"/>
    <rdfs:label>has widget</rdfs:label>
    <rdfs:comment>Relates a thing to its widget.</rdfs:comment>
    <rdfs:domain rdf:resource="{NS}/GoodClass"/>
    <rdfs:range rdf:resource="{NS}/Widget"/>
    <rdfs:subPropertyOf rdf:resource="{EXT}/hasPart"/>
    <owl:inverseOf rdf:resource="{NS}/isWidgetOf"/>
    <owl:equivalentProperty rdf:resource="{EXT}/hasWidgetAlias"/>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/isWidgetOf">
    <rdfs:label>is widget of</rdfs:label>
    <rdfs:comment>Inverse of has widget.</rdfs:comment>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/Widget">
    <rdfs:label>widget property</rdfs:label>
    <rdfs:comment>A property slugging like the Widget class.</rdfs:comment>
  </owl:ObjectProperty>
  <owl:DatatypeProperty rdf:about="{NS}/hasCount">
    <rdf:type rdf:resource="http://www.w3.org/2002/07/owl#FunctionalProperty"/>
    <rdfs:label>has count</rdfs:label>
    <rdfs:comment>The count.</rdfs:comment>
    <rdfs:domain rdf:resource="{NS}/GoodClass"/>
    <rdfs:range rdf:resource="http://www.w3.org/2001/XMLSchema#integer"/>
    <rdfs:subPropertyOf rdf:resource="{EXT}/hasNumber"/>
  </owl:DatatypeProperty>
  <owl:ObjectProperty rdf:about="{NS}/noDefProp">
    <rdfs:label>no def prop</rdfs:label>
    <rdfs:domain>
      <owl:Class>
        <owl:unionOf rdf:parseType="Collection">
          <rdf:Description rdf:about="{NS}/GoodClass"/>
          <rdf:Description rdf:about="{NS}/Widget"/>
        </owl:unionOf>
      </owl:Class>
    </rdfs:domain>
    <rdfs:range rdf:resource="{NS}/GoodClass"/>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/OldProp">
    <owl:deprecated rdf:datatype="http://www.w3.org/2001/XMLSchema#boolean">true</owl:deprecated>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/Index">
    <rdfs:label>index property</rdfs:label>
    <rdfs:comment>A property with a reserved stem.</rdfs:comment>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/hasThing">
    <rdfs:label>has thing lower</rdfs:label>
    <rdfs:comment>First of a slug-colliding pair.</rdfs:comment>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/HasThing">
    <rdfs:label>has thing upper</rdfs:label>
    <rdfs:comment>Second of a slug-colliding pair.</rdfs:comment>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{NS}/chainProp">
    <rdf:type rdf:resource="http://www.w3.org/2002/07/owl#TransitiveProperty"/>
    <rdfs:label>chain prop</rdfs:label>
    <rdfs:comment>Defined by a property chain.</rdfs:comment>
    <owl:propertyChainAxiom rdf:parseType="Collection">
      <rdf:Description rdf:about="{NS}/hasWidget"/>
      <rdf:Description rdf:about="{NS}/isWidgetOf"/>
    </owl:propertyChainAxiom>
  </owl:ObjectProperty>
  <owl:ObjectProperty rdf:about="{EXT}/externalProp">
    <rdfs:label>external prop</rdfs:label>
    <rdfs:comment>Defined outside the module; not emitted.</rdfs:comment>
  </owl:ObjectProperty>
</rdf:RDF>
"""
    # Same module plus a gate-failing class, for --include-ungated
    # composition (collateral mode must not exclude properties).
    RDF_UNGATED = RDF.replace(
        "</rdf:RDF>",
        f"""  <owl:Class rdf:about="{NS}/NoDefClass">
    <rdfs:label>no def class</rdfs:label>
  </owl:Class>
</rdf:RDF>
""",
    )

    def compile(self, root: Path, rdf: str, *extra: str):
        fibo = root / "fibo"
        module = fibo / "FND" / "Test"
        module.mkdir(parents=True)
        (module / "TestModule.rdf").write_text(rdf, encoding="utf-8")
        out = root / "out"
        result = subprocess.run(
            [sys.executable, str(COMPILER),
             "--fibo-dir", str(fibo), "--domain", "FND",
             "--module", "Test", "--out", str(out),
             "--release", "2026Q3", "--stale-after", "2026-12-31",
             "--generated-at", GENERATED_AT, *extra],
            capture_output=True, text=True,
        )
        return result, out

    def test_flag_off_emits_no_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out_off = self.compile(Path(tmp) / "off", self.RDF)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((out_off / "properties").exists())
            for name in ("index.md", "log.md", "provenance.json"):
                text = (out_off / name).read_text(encoding="utf-8")
                self.assertNotIn("propert", text.lower(), name)
            manifest = json.loads(
                (out_off / "provenance.json").read_text(encoding="utf-8"))
            self.assertNotIn("include_properties", manifest["statistics"])
            # Class concept files are byte-identical with the flag on;
            # only index/log/provenance gain property counts.
            result, out_on = self.compile(
                Path(tmp) / "on", self.RDF, "--include-properties")
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in ("good-class.md", "widget.md"):
                self.assertEqual((out_off / name).read_bytes(),
                                 (out_on / name).read_bytes(), name)

    def test_include_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(
                Path(tmp), self.RDF, "--include-properties")
            self.assertEqual(result.returncode, 0,
                             f"{result.stdout}\n{result.stderr}")
            props = sorted(p.name for p in (out / "properties").glob("*.md"))
            self.assertEqual(len(props), 10)
            # Class/property stem collision resolved by subdirectory;
            # reserved stem and property/property collision handled.
            self.assertIn("widget.md", props)
            self.assertTrue((out / "widget.md").is_file())
            self.assertIn("index-concept.md", props)
            self.assertIn("has-thing.md", props)
            self.assertIn("fnd-test-has-thing.md", props)
            self.assertNotIn("external-prop.md", props)

            has_widget = frontmatter(out / "properties" / "has-widget.md")
            self.assertEqual(has_widget["type"], "Ontology Property")
            self.assertEqual(has_widget["x-fibo-property-kind"], "object")
            self.assertEqual(has_widget["x-fibo-domain"],
                             [f"{self.NS}/GoodClass"])
            self.assertEqual(has_widget["x-fibo-range"],
                             [f"{self.NS}/Widget"])
            self.assertEqual(has_widget["x-fibo-subproperty-of"],
                             [f"{self.EXT}/hasPart"])
            self.assertEqual(has_widget["x-fibo-inverse-of"],
                             [f"{self.NS}/isWidgetOf"])
            self.assertEqual(has_widget["x-fibo-equivalent-property"],
                             [f"{self.EXT}/hasWidgetAlias"])
            self.assertEqual(has_widget["x-fibo-characteristics"],
                             ["functional"])
            self.assertIn("verified", has_widget)
            self.assertNotIn("x-fibo-gate", has_widget)
            self.assertEqual(has_widget["status"], "stable")

            # Not declared is an explicit empty list, not a missing key.
            is_widget_of = frontmatter(
                out / "properties" / "is-widget-of.md")
            self.assertEqual(is_widget_of["x-fibo-domain"], [])
            self.assertEqual(is_widget_of["x-fibo-range"], [])
            self.assertEqual(is_widget_of["x-fibo-subproperty-of"], [])
            self.assertEqual(is_widget_of["x-fibo-inverse-of"], [])
            self.assertNotIn("x-fibo-characteristics", is_widget_of)

            has_count = frontmatter(out / "properties" / "has-count.md")
            self.assertEqual(has_count["x-fibo-property-kind"], "datatype")
            self.assertEqual(
                has_count["x-fibo-range"],
                ["http://www.w3.org/2001/XMLSchema#integer"])

            # Anonymous domain expression: structural, not flattened
            # into the IRI list; missing definition -> unverified.
            no_def = frontmatter(out / "properties" / "no-def-prop.md")
            self.assertNotIn("verified", no_def)
            self.assertEqual(no_def["x-fibo-gate"], ["missing-definition"])
            self.assertEqual(no_def["x-fibo-domain"], [])
            self.assertEqual(no_def["x-fibo-domain-expressions"],
                             ["(GoodClass or Widget)"])
            self.assertEqual(no_def["x-fibo-range"],
                             [f"{self.NS}/GoodClass"])
            self.assertIn("no definition in the source ontology",
                          no_def["description"])

            old = frontmatter(out / "properties" / "old-prop.md")
            self.assertNotIn("verified", old)
            self.assertEqual(old["x-fibo-gate"],
                             ["missing-definition", "missing-label"])
            self.assertEqual(old["status"], "deprecated")
            self.assertEqual(old["title"], "OldProp")

            chain = frontmatter(out / "properties" / "chain-prop.md")
            self.assertEqual(chain["x-fibo-characteristics"],
                             ["transitive"])
            self.assertEqual(
                chain["x-fibo-property-chains"],
                [f"{self.NS}/hasWidget o {self.NS}/isWidgetOf"])

            # Typed fields only: no markdown links in property bodies.
            for name in props:
                body = (out / "properties" / name).read_text(
                    encoding="utf-8")
                self.assertNotIn("](", body, name)

            index = (out / "index.md").read_text(encoding="utf-8")
            self.assertIn(
                "10 properties defined in the module (9 object, "
                "1 datatype) emitted under `properties/`: "
                "8 machine-confirmed, 2 unverified; 1 deprecated",
                index)
            self.assertIn("](properties/has-widget.md)", index)
            log = (out / "log.md").read_text(encoding="utf-8")
            self.assertIn("8 machine-confirmed, 2 unverified, "
                          "1 deprecated", log)
            self.assertIn("Property slug collisions disambiguated", log)

            manifest = json.loads(
                (out / "provenance.json").read_text(encoding="utf-8"))
            stats = manifest["statistics"]
            self.assertTrue(stats["include_properties"])
            self.assertEqual(stats["properties_defined_in_module"], 10)
            self.assertEqual(stats["object_properties"], 9)
            self.assertEqual(stats["datatype_properties"], 1)
            self.assertEqual(stats["properties_machine_confirmed"], 8)
            self.assertEqual(stats["properties_unverified"], 2)
            self.assertEqual(stats["properties_deprecated"], 1)
            self.assertEqual(stats["properties_skipped_external"], 1)
            self.assertEqual(len(stats["property_slug_collisions"]), 1)
            self.assertEqual(stats["entities_projected"], 2)
            self.assertEqual(stats["concepts_projected"], 12)

            result = subprocess.run(
                [sys.executable, str(VALIDATE_PY), str(out), "--json"],
                capture_output=True, text=True)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["errors"], 0, result.stdout)

    def test_composes_with_include_ungated_collateral(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(
                Path(tmp), self.RDF_UNGATED,
                "--include-ungated", "--ungated-mode", "collateral",
                "--include-properties")
            self.assertEqual(result.returncode, 0,
                             f"{result.stdout}\n{result.stderr}")
            # Collateral mode excludes the gate-failing class...
            self.assertFalse((out / "no-def-class.md").exists())
            # ...but properties are tiered, never excluded.
            props = sorted(p.name for p in (out / "properties").glob("*.md"))
            self.assertEqual(len(props), 10)
            index = (out / "index.md").read_text(encoding="utf-8")
            self.assertIn("gate-failing excluded", index)
            self.assertIn("Property coverage", index)

    def test_properties_do_not_rescue_class_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.compile(
                Path(tmp), self.RDF_UNGATED, "--include-properties")
            self.assertEqual(result.returncode, 1)
            self.assertIn("OWL consistency check FAILED", result.stderr)
            self.assertFalse(out.exists())

    def test_deterministic_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result, out1 = self.compile(
                Path(tmp) / "a", self.RDF, "--include-properties")
            self.assertEqual(result.returncode, 0, result.stderr)
            result, out2 = self.compile(
                Path(tmp) / "b", self.RDF, "--include-properties")
            self.assertEqual(result.returncode, 0, result.stderr)
            files1 = sorted(
                p.relative_to(out1) for p in out1.rglob("*") if p.is_file())
            files2 = sorted(
                p.relative_to(out2) for p in out2.rglob("*") if p.is_file())
            self.assertEqual(files1, files2)
            for rel in files1:
                self.assertEqual((out1 / rel).read_bytes(),
                                 (out2 / rel).read_bytes(), str(rel))



if __name__ == "__main__":
    unittest.main()
