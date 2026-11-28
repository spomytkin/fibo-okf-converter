# Verification log — 2026-11-28

Local setup verification for the `fibo-okf-converter` skeleton (part 1).
All commands run from the repo root
`~/workspace/goals/grow-okf-runtime-adoption/fibo-okf-converter`
unless stated otherwise. Environment: Python 3.12.3, PyYAML 6.0.1.
Upstream input (read-only, not modified):
`~/workspace/goals/grow-okf-runtime-adoption/hidden_files/okf-upstream`,
commit `527e81aff55992be21507e97004286789126f88c` ("Update SPEC.md",
2026-11-18).

## 1. Skill install: copy from upstream (documented fallback)

Upstream README ("Agent skills") documents plugin install for Claude Code /
Codex / Antigravity, and for a tool without plugin support: "Copy a folder
from `skills/` to `~/.agents/skills/` … or to `~/.gemini/config/skills/`".
This host has no Claude Code / Codex / Antigravity plugin install, so the
copy route was used, copying into this repo's `skills/` instead of a
host-global skills dir so the pinned skills travel with the repo.

Commands:

```bash
mkdir -p skills converter bundles docs
cp -r <upstream>/skills/okf-generate skills/okf-generate
cp -r <upstream>/skills/okf-consume  skills/okf-consume
cp -r <upstream>/skills/.claude-plugin skills/.claude-plugin
cp -r <upstream>/skills/.codex-plugin  skills/.codex-plugin
diff -r <upstream>/skills/okf-generate skills/okf-generate
diff -r <upstream>/skills/okf-consume  skills/okf-consume
diff -r <upstream>/skills skills
```

Outcome: **PASS.** All `diff -r` runs produced no output. The two skill
folders are byte-identical to upstream at commit 527e81a, and after also
copying the hidden plugin manifests (`.claude-plugin/plugin.json`,
`.codex-plugin/plugin.json` — plugin name `okf`, version `0.1.0`) the
whole `skills/` directory is byte-identical to upstream.

## 2. Skill frontmatter parses

Command (Python, `yaml.safe_load` on the `---` frontmatter block of each
`SKILL.md`):

```bash
python3 -c "import yaml; print('PyYAML', yaml.__version__)"
python3 - <<'EOF'
import re, yaml
from pathlib import Path
for name in ("okf-generate", "okf-consume"):
    text = (Path("skills")/name/"SKILL.md").read_text()
    fm = yaml.safe_load(re.match(r"---\n(.*?)\n---\n", text, re.S).group(1))
    print(name, "->", fm)
EOF
```

Outcome: **PASS.** Both frontmatter blocks parse.

- `okf-generate` -> `name: okf-generate`, `license: Apache-2.0`,
  `metadata: {version: "0.1.0", publisher: google}`; description: "Create,
  update, migrate, repair, or validate an Open Knowledge Format (OKF) v0.3
  bundle, including recording a verification. …"
- `okf-consume` -> `name: okf-consume`, `license: Apache-2.0`,
  `metadata: {version: "0.1.0", publisher: google}`; description: "Answer
  questions from an Open Knowledge Format (OKF) bundle … and report the
  provenance, trust tier, freshness, and attestation status of every concept
  used."

## 3. validate.py against upstream sample bundles

Commands:

```bash
python3 skills/okf-generate/scripts/validate.py <upstream>/bundles/ga4
python3 skills/okf-generate/scripts/validate.py <upstream>/bundles/acme_retail
python3 skills/okf-generate/scripts/validate.py <upstream>/bundles/stackoverflow
python3 skills/okf-generate/scripts/validate.py <upstream>/bundles/crypto_bitcoin
python3 skills/okf-generate/scripts/validate.py --strict <upstream>/bundles/ga4
```

Outcome: **PASS — all four bundles conformant, 0 errors / 0 warnings.**

```
ga4:            14 files checked: 0 errors, 0 warnings, 0 info. The bundle is conformant.  (exit 0)
acme_retail:    17 files checked: 0 errors, 0 warnings, 0 info. The bundle is conformant.  (exit 0)
stackoverflow:  32 files checked: 0 errors, 0 warnings, 0 info. The bundle is conformant.  (exit 0)
crypto_bitcoin: 15 files checked: 0 errors, 0 warnings, 0 info. The bundle is conformant.  (exit 0)
ga4 --strict:   14 files checked: 0 errors, 0 warnings, 0 info. The bundle is conformant.  (exit 0)
```

(The two required bundles are `ga4` and `acme_retail`; `stackoverflow` and
`crypto_bitcoin` were run as extra coverage, plus `--strict` on `ga4`.)

## 4. scan.py (okf-consume side) smoke check

Commands:

```bash
python3 skills/okf-consume/scripts/scan.py <upstream>/bundles/ga4
python3 skills/okf-consume/scripts/scan.py --unverified <upstream>/bundles/acme_retail
```

Outcome: **PASS** (exit 0 both).

- `ga4`: "Bundle GA4 Google Merchandise Store (BigQuery public data):
  9 concepts, okf_version 0.3 … Types: Reference 7, BigQuery Dataset 1,
  BigQuery Table 1. Trust: human-reviewed 0, machine-confirmed 0,
  unverified 9. Stale 0, deprecated 0, draft 0, not current 0."
- `acme_retail --unverified`: "Bundle Acme Retail: 9 concepts, okf_version
  0.3 … Types: Metric 3, Attested Computation 2, Policy 2, Skill 1,
  BigQuery Table 1. Trust: human-reviewed 8, machine-confirmed 0,
  unverified 1. … Showing 1 concepts that match the filters." (the one
  unverified concept is `skills/run-on-bq`.)

## 5. Skeleton structure

Command:

```bash
find . -type f | sort
```

Outcome: **PASS.** Files present:

```
./README.md
./VERIFICATION.md
./converter/.gitkeep
./converter/README.md
./bundles/.gitkeep
./docs/CONVERSION-DESIGN.md
./skills/.claude-plugin/plugin.json
./skills/.codex-plugin/plugin.json
./skills/okf-consume/SKILL.md
./skills/okf-consume/references/trust.md
./skills/okf-consume/scripts/scan.py
./skills/okf-generate/SKILL.md
./skills/okf-generate/references/attested-computations.md
./skills/okf-generate/references/frontmatter.md
./skills/okf-generate/references/migration.md
./skills/okf-generate/references/templates.md
./skills/okf-generate/scripts/validate.py
```

## 6. What was NOT done / needs a decision

- **No plugin install attempted.** The upstream plugin route (Claude Code /
  Codex / Antigravity marketplace install) was not run — this host has no
  such plugin host, and the task is a local repo setup. The documented
  copy fallback was used instead. If Sergey later wants the skills in a
  plugin host, run the marketplace commands from the upstream README.
- **No FIBO release pinned yet.** The design doc records the pin format
  (`fibo_release: "2026Q3"`) but no release was chosen; part 3 picks it.
- **FIBO clone untouched.** The `edmcouncil/fibo` clone still downloading
  into `hidden_files/fibo` was not waited for and not touched, per the task.
- **No converter code, no bundles, nothing published or pushed.** As
  specified: scaffolding only.
