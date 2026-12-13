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


if __name__ == "__main__":
    unittest.main()
