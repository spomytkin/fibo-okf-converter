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


if __name__ == "__main__":
    unittest.main()
