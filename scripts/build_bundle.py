#!/usr/bin/env python3
"""Repeatable producer build for FIBO -> OKF bundles.

Runs the fibo-okf-compiler for one module, then validates the result with
the upstream OKF validator, the OKF Runtime (when a checkout is given),
and okf-schema (when installed), and writes the machine-readable
``validation.json`` into the bundle. Outputs are what get committed to the
bundle repo (spomytkin/fibo-okf-bundle); the converter and the FIBO
checkout stay on the producer side and are never committed there.

Usage (producer side):
    python3 scripts/build_bundle.py --fibo-dir <fibo-at-pinned-release> \\
        --module Organizations --release 2026Q3 \\
        --stale-after 2026-12-31 --out bundles/fibo-fnd-organizations \\
        --runtime <okf-runtime-checkout> \\
        [--generated-at 2026-11-28T20:58:58Z] [--force] \\
        [--sync-to <bundle-repo-path>]

Environment:
    FIBO_DIR      default --fibo-dir
    OKF_RUNTIME   default --runtime (a checkout of spomytkin/OKF-Runtime;
                  the v0.3 branch codex/okf-v0.3-consumer for v0.3 bundles)
    PYTHON        python to run the tools with (default: sys.executable)

Exit status: 0 when the bundle builds and every enabled check passes;
1 when the compiler fails or any enabled check fails. A skipped check
(no --runtime, no okf-schema on PATH) is recorded as skipped, not as
a pass, so a green build never silently omits a check.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPILER = REPO_ROOT / "converter" / "fibo_to_okf.py"
VALIDATE_PY = REPO_ROOT / "skills" / "okf-generate" / "scripts" / "validate.py"
UPSTREAM_SKILLS_REF = "open-knowledge-format/open-knowledge-format@527e81a (okf-generate 0.1.0)"


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                          capture_output=True, text=True)


def git_head(directory: Path) -> str | None:
    result = run(["git", "-C", str(directory), "rev-parse", "HEAD"])
    return result.stdout.strip() or None if result.returncode == 0 else None


def runtime_command(runtime: Path, bundle: Path, cache_dir: Path, *args: str) -> dict:
    """Run one OKF Runtime CLI command; return a JSON-safe record."""
    cmd = [sys.executable, "-B", "-m", "okf_runtime.cli",
           "--root", str(bundle), "--cache-dir", str(cache_dir), *args]
    result = run(cmd, cwd=runtime)
    record: dict = {"command": " ".join(cmd[3:]), "exit_code": result.returncode}
    try:
        record["output"] = json.loads(result.stdout) if result.stdout.strip() else None
    except json.JSONDecodeError:
        record["output"] = result.stdout.strip()[:2000]
    if result.stderr.strip():
        record["stderr"] = result.stderr.strip()[:2000]
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and validate one FIBO module bundle.")
    parser.add_argument("--fibo-dir", default=os.environ.get("FIBO_DIR"),
                        help="FIBO checkout at the pinned release (or $FIBO_DIR)")
    parser.add_argument("--domain", default="FND", help="FIBO domain (default %(default)s)")
    parser.add_argument("--module", default="Organizations", help="module name (default %(default)s)")
    parser.add_argument("--release", required=True, help="pinned FIBO release, e.g. 2026Q3")
    parser.add_argument("--release-commit", default=None, help="override the discovered git revision")
    parser.add_argument("--stale-after", default="2026-12-31", help="stale_after date")
    parser.add_argument("--out", required=True, help="output bundle directory")
    parser.add_argument("--runtime", default=os.environ.get("OKF_RUNTIME"),
                        help="OKF Runtime checkout for conformance/trust/lint checks (or $OKF_RUNTIME)")
    parser.add_argument("--generated-at", default=None,
                        help="RFC 3339 timestamp for generated.at (default: now, UTC)")
    parser.add_argument("--compiler-version", default="0.2.0", help="compiler version")
    parser.add_argument("--force", action="store_true", help="rebuild into an existing output directory")
    parser.add_argument("--sync-to", default=None,
                        help="bundle-repo path to copy the built bundle into (bundles/<name>)")
    parser.add_argument("--include-ungated", action="store_true",
                        help="tiered emission: pass --include-ungated to the compiler "
                             "(gate-failing classes emitted unverified)")
    parser.add_argument("--ungated-mode", choices=("all", "collateral"), default="all",
                        help="with --include-ungated: 'all' or 'collateral' "
                             "(default: %(default)s)")
    parser.add_argument("--include-properties", action="store_true",
                        help="pass --include-properties to the compiler "
                             "(property concepts under properties/)")
    args = parser.parse_args(argv)

    if not args.fibo_dir:
        print("build_bundle.py: --fibo-dir is required (or set $FIBO_DIR)", file=sys.stderr)
        return 2
    fibo_dir = Path(args.fibo_dir)
    # Absolute output path: the runtime commands run with cwd=runtime, so a
    # relative --root would resolve against the runtime checkout instead.
    out_dir = Path(args.out).resolve()
    if out_dir.exists() and any(out_dir.iterdir()):
        if not args.force:
            print(f"build_bundle.py: output already exists and is not empty: {out_dir} (use --force to rebuild)",
                  file=sys.stderr)
            return 2
        shutil.rmtree(out_dir)

    generated_at = args.generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Compile.
    compile_cmd = [sys.executable, str(COMPILER),
                   "--fibo-dir", str(fibo_dir), "--domain", args.domain,
                   "--module", args.module, "--out", str(out_dir),
                   "--release", args.release, "--stale-after", args.stale_after,
                   "--compiler-version", args.compiler_version,
                   "--generated-at", generated_at]
    if args.release_commit:
        compile_cmd += ["--release-commit", args.release_commit]
    if args.include_ungated:
        compile_cmd += ["--include-ungated", "--ungated-mode", args.ungated_mode]
    if args.include_properties:
        compile_cmd += ["--include-properties"]
    result = run(compile_cmd)
    print(result.stdout, end="")
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr, end="")
        return 1

    checks: dict = {}
    failures: list[str] = []

    # 2. Upstream OKF validator (skills/okf-generate, pinned at UPSTREAM_SKILLS_REF).
    result = run([sys.executable, str(VALIDATE_PY), str(out_dir), "--json"])
    try:
        summary = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        summary = {}
    checks["validate_py"] = {
        "tool": f"okf-generate validate.py ({UPSTREAM_SKILLS_REF})",
        "exit_code": result.returncode,
        "errors": summary.get("errors", "?"),
        "warnings": summary.get("warnings", "?"),
        "info": summary.get("info", "?"),
        "verdict": summary.get("verdict", result.stdout.strip()[:500]),
    }
    if result.returncode != 0:
        failures.append(f"validate.py failed (exit {result.returncode}): {result.stdout.strip()[:500]}")

    # 3. OKF Runtime checks (conformance / trust / lint-links / bundle-info).
    runtime = Path(args.runtime) if args.runtime else None
    if runtime and (runtime / "okf_runtime").is_dir():
        # Disposable runtime cache outside the repo (never committed).
        cache_dir = Path(tempfile.mkdtemp(prefix="okf-cache-"))
        runtime_ref = git_head(runtime) or "unknown"
        commands = {}
        for name, cmd_args in (
            ("bundle-info", ["bundle-info"]),
            ("conformance", ["conformance"]),
            ("trust", ["trust"]),
            ("lint-links", ["lint-links"]),
        ):
            commands[name] = runtime_command(runtime, out_dir, cache_dir, *cmd_args)
            if commands[name]["exit_code"] != 0:
                failures.append(f"runtime {name} failed (exit {commands[name]['exit_code']})")
        conformance = commands["conformance"].get("output") or {}
        if isinstance(conformance, dict) and conformance.get("conformant") is False:
            failures.append(f"runtime conformance: {conformance.get('errors', conformance)}")
        checks["okf_runtime"] = {
            "tool": f"OKF Runtime @ {runtime_ref}",
            "commands": commands,
        }
    else:
        checks["okf_runtime"] = {
            "status": "skipped",
            "reason": "no --runtime checkout given (or $OKF_RUNTIME unset)",
        }

    # 4. okf-schema (optional third check, when installed).
    okf_schema = shutil.which("okf-schema")
    if okf_schema:
        result = run([okf_schema, "validate", "--path", str(out_dir)])
        checks["okf_schema"] = {
            "tool": "okf-schema",
            "exit_code": result.returncode,
            "output": (result.stdout + result.stderr).strip()[:2000],
        }
        if result.returncode != 0:
            failures.append(f"okf-schema failed (exit {result.returncode})")
    else:
        checks["okf_schema"] = {"status": "skipped", "reason": "okf-schema not on PATH"}

    verdict = "pass" if not failures else "fail"
    validation = {
        "bundle": out_dir.name,
        "generated_at": generated_at,
        "verdict": verdict,
        "failures": failures,
        "checks": checks,
    }
    # Scrub local absolute paths before writing: the manifest is committed
    # to the public bundle repo, where /home/... paths do not belong.
    # (The runtime commands need absolute paths at run time; the record
    # keeps the bundle-relative form.)
    validation_text = json.dumps(validation, indent=2, ensure_ascii=False, sort_keys=True)
    validation_text = validation_text.replace(str(out_dir), out_dir.name)
    (out_dir / "validation.json").write_text(validation_text + "\n", encoding="utf-8")
    print(f"build_bundle.py: validation verdict: {verdict} "
          f"(validate.py errors={checks['validate_py']['errors']}, "
          f"warnings={checks['validate_py']['warnings']}, info={checks['validate_py']['info']})")
    if failures:
        for failure in failures:
            print(f"build_bundle.py: FAIL: {failure}", file=sys.stderr)
        return 1

    # 5. Optional sync into the bundle repo.
    if args.sync_to:
        target = Path(args.sync_to) / out_dir.name
        if target.exists():
            if not args.force:
                print(f"build_bundle.py: sync target already exists: {target} (use --force)", file=sys.stderr)
                return 2
            shutil.rmtree(target)
        shutil.copytree(out_dir, target)
        print(f"build_bundle.py: synced bundle to {target}")

    print(f"build_bundle.py: built {out_dir} (verdict: {verdict})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
