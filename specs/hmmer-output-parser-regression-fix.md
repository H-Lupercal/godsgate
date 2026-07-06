# HMMER Output Parser Regression Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Godsgate parse HMMER table rows that omit target descriptions, and distinguish disabled IQ-TREE from missing IQ-TREE.

**Architecture:** Keep the current lightweight whitespace parsers and tighten only their minimum-column gates. Add focused unit regressions that exercise descriptionless rows without requiring local HMMER binaries, then add one message-level IQ-TREE test for honest capability reporting.

**Tech Stack:** Python 3.11+, stdlib `unittest`/`tempfile`/`pathlib`, existing Godsgate dataclasses, `pytest`, `pyflakes`.

---

## Evidence Ledger

This section records the evidence this plan depends on. Claims not listed here are not used as implementation premises.

1. Current profile-HMM parser skips rows before reading fields.
   Evidence: [bioagent/integrations/hmmer_profile.py](../bioagent/integrations/hmmer_profile.py:88) reads non-comment rows, splits on whitespace, skips `len(columns) < 19`, then uses `columns[0]`, `columns[1]`, `columns[4]`, `columns[5]`, and `" ".join(columns[18:])`.

2. A descriptionless 18-column `tblout`-shape row is currently dropped.
   Evidence command:

   ```bash
   python3 - <<'PY'
   from pathlib import Path
   from tempfile import TemporaryDirectory
   from bioagent.integrations.hmmer_profile import parse_tblout
   row = 'target1 - query - 1e-20 75.5 0.0 1e-20 75.5 0.0 1 1 1 1 1 1 1 1\n'
   with TemporaryDirectory() as d:
       path = Path(d) / 'hits.tblout'
       path.write_text(row, encoding='utf-8')
       hits = parse_tblout(path)
   print(len(row.split()), len(hits))
   PY
   ```

   Observed output:

   ```text
   18 0
   ```

3. The existing profile-HMM test covers only a row with a description, so it does not detect the 18-column case.
   Evidence: [tests/test_phylogeny_hmm_pack.py](../tests/test_phylogeny_hmm_pack.py:103) writes `"target1 ... obvious match"` and asserts `description == "obvious match"` at line 128. The targeted test currently passes:

   ```bash
   python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_profile_hmm_controller_builds_and_parses_search_hits_without_dead_hmm_path -q
   ```

   Observed output:

   ```text
   .                                                                        [100%]
   1 passed in 0.13s
   ```

4. Local HMMER 3.4 generated output does not support the stronger claim that a FASTA header `>target1` necessarily produces 18 `tblout` columns. In this environment, HMMER writes a trailing `-` placeholder, giving 19 columns.
   Evidence command:

   ```bash
   python3 - <<'PY'
   from pathlib import Path
   from tempfile import TemporaryDirectory
   import subprocess
   hmmbuild = '/home/neil/miniconda3/envs/godsgate/bin/hmmbuild'
   hmmsearch = '/home/neil/miniconda3/envs/godsgate/bin/hmmsearch'
   with TemporaryDirectory() as d:
       root = Path(d)
       aln = root / 'aln.fasta'
       hmm = root / 'profile.hmm'
       targets = root / 'targets.fasta'
       tbl = root / 'hits.tblout'
       aln.write_text('>a\nMKTAYIAKQRQISFVKSHFS\n>b\nMKTAYIAKQRQISFVKSHFS\n>c\nMKTAYIAKQRQISFVKSHFS\n', encoding='utf-8')
       targets.write_text('>target1\nMKTAYIAKQRQISFVKSHFS\n', encoding='utf-8')
       subprocess.run([hmmbuild, '-n', 'family', str(hmm), str(aln)], check=True, capture_output=True, text=True)
       subprocess.run([hmmsearch, '--tblout', str(tbl), '-E', '10', str(hmm), str(targets)], check=True, capture_output=True, text=True)
       data_lines = [line for line in tbl.read_text(encoding='utf-8').splitlines() if line and not line.startswith('#')]
       print(data_lines[0])
       print('column_count=', len(data_lines[0].split()))
   PY
   ```

   Observed output:

   ```text
   target1              -          family               -            8.9e-22   63.1   6.4   9.2e-22   63.0   6.4   1.0   1   0   0   1   1   1   1 -
   column_count= 19
   ```

   Implementation consequence: fix parser tolerance for absent description tokens, but do not claim every modern HMMER no-description target produces 18 columns.

5. Current domain parser skips rows before reading fields.
   Evidence: [bioagent/pipeline/domains.py](../bioagent/pipeline/domains.py:63) splits `--domtblout` rows, skips `len(columns) < 23`, then uses `columns[0]`, `columns[1]`, `columns[17]`, `columns[18]`, and `" ".join(columns[22:])`.

6. A descriptionless 22-column `domtblout`-shape row is currently dropped.
   Evidence command:

   ```bash
   python3 - <<'PY'
   from bioagent.config import DomainSettings
   from bioagent.pipeline.domains import DomainAnnotator
   row = 'Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95\n'
   ann = DomainAnnotator(DomainSettings())._parse_domtbl(row)
   print(len(row.split()), len(ann))
   PY
   ```

   Observed output:

   ```text
   22 0
   ```

7. Local generated HMMER 3.4 `--domtblout` for a no-description target writes a trailing `-` placeholder, giving 23 columns.
   Evidence command:

   ```bash
   python3 - <<'PY'
   from pathlib import Path
   from tempfile import TemporaryDirectory
   import subprocess
   hmmbuild = '/home/neil/miniconda3/envs/godsgate/bin/hmmbuild'
   hmmsearch = '/home/neil/miniconda3/envs/godsgate/bin/hmmsearch'
   with TemporaryDirectory() as d:
       root = Path(d)
       aln = root / 'aln.fasta'
       hmm = root / 'profile.hmm'
       targets = root / 'targets.fasta'
       dom = root / 'hits.domtblout'
       aln.write_text('>a\nMKTAYIAKQRQISFVKSHFS\n>b\nMKTAYIAKQRQISFVKSHFS\n>c\nMKTAYIAKQRQISFVKSHFS\n', encoding='utf-8')
       targets.write_text('>target1\nMKTAYIAKQRQISFVKSHFS\n', encoding='utf-8')
       subprocess.run([hmmbuild, '-n', 'family', str(hmm), str(aln)], check=True, capture_output=True, text=True)
       subprocess.run([hmmsearch, '--domtblout', str(dom), '-E', '10', str(hmm), str(targets)], check=True, capture_output=True, text=True)
       data_lines = [line for line in dom.read_text(encoding='utf-8').splitlines() if line and not line.startswith('#')]
       print(data_lines[0])
       print('column_count=', len(data_lines[0].split()))
   PY
   ```

   Observed output:

   ```text
   target1              -             20 family               -             20   8.9e-22   63.1   6.4   1   1   9.2e-22   9.2e-22   63.0   6.4     1    20     1    20     1    20 0.99 -
   column_count= 23
   ```

8. HMMER manpages in the local conda environment confirm `--tblout` and `--domtblout` are simple space-delimited parseable tables.
   Evidence: local HMMER 3.4 manpage excerpts:
   - `hmmsearch.1` says `--tblout` saves a space-delimited per-target table and `--domtblout` saves a space-delimited per-domain table.
   - `hmmscan.1` says `--tblout` saves a space-delimited per-target model table and `--domtblout` saves a space-delimited per-domain table.

9. IQ-TREE disabled and IQ-TREE missing-binary paths currently report the same message.
   Evidence: [bioagent/integrations/iqtree.py](../bioagent/integrations/iqtree.py:38) raises `IqtreeUnavailableError("IQ-TREE binary not found in PATH.")` when `settings.enabled` is false, and line 43 raises the same message when `resolve_binary()` returns `None`. A local disabled-settings probe printed `IQ-TREE binary not found in PATH.`

10. Current pyflakes output includes unrelated unused imports and locals beyond the parser/IQ-TREE files.
    Evidence command:

    ```bash
    python3 -m pyflakes bioagent tests
    ```

    Observed output includes parser-unrelated files such as `bioagent/integrations/ncbi.py`, `bioagent/galaxy_capabilities/matrix.py`, `bioagent/research/run_preview.py`, `bioagent/pipeline/bulk_rnaseq.py`, and test modules. This plan excludes broad pyflakes cleanup to keep the parser fix scoped.

## Fixed Scope

Implement exactly these changes:

- Change `parse_tblout()` so rows with the 18 fixed `tblout` fields parse successfully when the target description token is absent.
- Change `DomainAnnotator._parse_domtbl()` so rows with the 22 fixed `domtblout` fields parse successfully when the target description token is absent.
- Change `IqtreeController.run()` so disabled settings raise a disabled-settings message, while unresolved binaries keep the existing missing-binary message.
- Add regression tests that fail before implementation and pass after implementation.

Do not implement these changes:

- Do not rewrite HMMER parsing with Biopython or another dependency.
- Do not normalize generated HMMER placeholder descriptions from `"-"` to `""`; existing behavior for placeholder descriptions remains unchanged.
- Do not change `hmmbuild`, `hmmsearch`, or `hmmscan` subprocess invocation.
- Do not change capability gating, workflow routing, manuscript generation, or validation behavior.
- Do not perform broad pyflakes cleanup in this change set.

Open questions: none.

## File Structure

Modify:

- `bioagent/integrations/hmmer_profile.py`
  - Responsibility: parse `hmmsearch --tblout` hit rows into `ProfileHmmHit`.
  - Change: lower the minimum accepted row length from 19 to 18.

- `bioagent/pipeline/domains.py`
  - Responsibility: parse `hmmscan`/HMMER `--domtblout` domain rows into `DomainAnnotation`.
  - Change: lower the minimum accepted row length from 23 to 22.

- `bioagent/integrations/iqtree.py`
  - Responsibility: report IQ-TREE unavailable states honestly.
  - Change: emit a disabled-settings message when `settings.enabled` is false.

- `tests/test_phylogeny_hmm_pack.py`
  - Responsibility: existing controller and parser tests for IQ-TREE/profile-HMM pack.
  - Change: add direct `parse_tblout()` no-description regression and disabled IQ-TREE message assertion.

Create:

- `tests/test_domain_parsing.py`
  - Responsibility: focused unit tests for domain table parsing without requiring local Pfam or HMMER binaries.

Delete: none.

## Required Data Contracts

`hmmsearch --tblout` parsing:

- Minimum accepted data row length: 18 columns.
- Rejected malformed row length: 17 columns or fewer.
- `target_name`: `columns[0]`.
- `accession`: `None` when `columns[1] == "-"`, otherwise `columns[1]`.
- `evalue`: `float(columns[4])`.
- `score`: `float(columns[5])`.
- `description`: `" ".join(columns[18:])`.
- Descriptionless 18-column row therefore produces `description == ""`.
- Existing 19-column generated no-description row ending in `-` still produces `description == "-"`.

`hmmscan`/HMMER `--domtblout` parsing:

- Minimum accepted data row length: 22 columns.
- Rejected malformed row length: 21 columns or fewer.
- `name`: `columns[0]`.
- `accession`: `None` when `columns[1] == "-"`, otherwise `columns[1]`.
- `description`: `" ".join(columns[22:])`.
- `start`: `int(columns[17])`.
- `end`: `int(columns[18])`.
- `evidence`: `"hmmscan"`.
- Descriptionless 22-column row therefore produces `description == ""`.
- Existing 23-column generated no-description row ending in `-` still produces `description == "-"`.

IQ-TREE unavailable reporting:

- Disabled settings: `IqtreeUnavailableError("IQ-TREE is disabled in settings.")`.
- Binary unresolved while enabled: `IqtreeUnavailableError("IQ-TREE binary not found in PATH.")`.
- Too-few taxa behavior remains unchanged.

## Task 1: Red Tests For Profile-HMM `tblout`

**Files:**
- Modify: `tests/test_phylogeny_hmm_pack.py`
- Test command: `python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_parse_tblout_accepts_descriptionless_rows -q`

- [ ] **Step 1: Add the failing parser test**

Add this method inside `class PhylogenyHmmControllerTests(unittest.TestCase):`, immediately after `test_profile_hmm_controller_builds_and_parses_search_hits_without_dead_hmm_path`.

```python
    def test_parse_tblout_accepts_descriptionless_rows(self) -> None:
        module = importlib.import_module("bioagent.integrations.hmmer_profile")

        with tempfile.TemporaryDirectory() as tempdir:
            tblout = Path(tempdir) / "hits.tblout"
            tblout.write_text(
                "# comment rows are ignored\n"
                "target_no_desc - query - 2e-08 42.0 0.0 2e-08 42.0 0.0 1.0 1 0 0 1 1 1 1\n",
                encoding="utf-8",
            )
            hits = module.parse_tblout(tblout)

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target_name, "target_no_desc")
        self.assertIsNone(hits[0].accession)
        self.assertAlmostEqual(hits[0].evalue, 2e-08)
        self.assertAlmostEqual(hits[0].score, 42.0)
        self.assertEqual(hits[0].description, "")
```

- [ ] **Step 2: Verify the test fails for the intended reason**

Run:

```bash
python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_parse_tblout_accepts_descriptionless_rows -q
```

Expected output before implementation:

```text
F                                                                        [100%]
FAILED tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_parse_tblout_accepts_descriptionless_rows - AssertionError: 0 != 1
```

If the failure is an import error, syntax error, or any assertion other than `len(hits)`, stop and fix the test code before touching implementation.

## Task 2: Implement Profile-HMM Parser Threshold

**Files:**
- Modify: `bioagent/integrations/hmmer_profile.py`
- Test command: `python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_parse_tblout_accepts_descriptionless_rows tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_profile_hmm_controller_builds_and_parses_search_hits_without_dead_hmm_path -q`

- [ ] **Step 1: Change only the minimum-column gate**

Replace the current guard:

```python
        if len(columns) < 19:
            continue
```

with:

```python
        if len(columns) < 18:
            continue
```

Do not change the `ProfileHmmHit(...)` field mapping.

- [ ] **Step 2: Verify the new regression and existing described-row test pass**

Run:

```bash
python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_parse_tblout_accepts_descriptionless_rows tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_profile_hmm_controller_builds_and_parses_search_hits_without_dead_hmm_path -q
```

Expected output:

```text
..                                                                       [100%]
2 passed
```

- [ ] **Step 3: Commit the profile-HMM parser fix**

Run:

```bash
git add bioagent/integrations/hmmer_profile.py tests/test_phylogeny_hmm_pack.py
git commit -m "fix: parse descriptionless hmmer tblout hits"
```

Expected result: one commit containing only the profile-HMM parser threshold and its regression test.

## Task 3: Red Tests For Domain `domtblout`

**Files:**
- Create: `tests/test_domain_parsing.py`
- Test command: `python3 -m pytest tests/test_domain_parsing.py -q`

- [ ] **Step 1: Create the focused domain parser test file**

Create `tests/test_domain_parsing.py` with exactly this content:

```python
from __future__ import annotations

import unittest

from bioagent.config import DomainSettings
from bioagent.pipeline.domains import DomainAnnotator


class DomainParsingTests(unittest.TestCase):
    def test_parse_domtbl_accepts_descriptionless_rows(self) -> None:
        annotator = DomainAnnotator(DomainSettings())

        domains = annotator._parse_domtbl(
            "# comment rows are ignored\n"
            "Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 "
            "1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95\n"
        )

        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0].name, "Kinase")
        self.assertEqual(domains[0].accession, "PF00069.1")
        self.assertEqual(domains[0].description, "")
        self.assertEqual(domains[0].start, 10)
        self.assertEqual(domains[0].end, 100)
        self.assertEqual(domains[0].evidence, "hmmscan")

    def test_parse_domtbl_preserves_multiword_descriptions(self) -> None:
        annotator = DomainAnnotator(DomainSettings())

        domains = annotator._parse_domtbl(
            "Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 "
            "1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95 "
            "Protein kinase domain\n"
        )

        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0].description, "Protein kinase domain")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Verify the new no-description test fails for the intended reason**

Run:

```bash
python3 -m pytest tests/test_domain_parsing.py -q
```

Expected output before implementation:

```text
F.                                                                       [100%]
FAILED tests/test_domain_parsing.py::DomainParsingTests::test_parse_domtbl_accepts_descriptionless_rows - AssertionError: 0 != 1
```

If both tests fail, confirm the fixture row has exactly 22 whitespace-separated columns before the description. The expected row is:

```text
Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95
```

## Task 4: Implement Domain Parser Threshold

**Files:**
- Modify: `bioagent/pipeline/domains.py`
- Test command: `python3 -m pytest tests/test_domain_parsing.py -q`

- [ ] **Step 1: Change only the minimum-column gate**

Replace the current guard:

```python
            if len(columns) < 23:
                continue
```

with:

```python
            if len(columns) < 22:
                continue
```

Do not change the `DomainAnnotation(...)` field mapping.

- [ ] **Step 2: Verify domain parser tests pass**

Run:

```bash
python3 -m pytest tests/test_domain_parsing.py -q
```

Expected output:

```text
..                                                                       [100%]
2 passed
```

- [ ] **Step 3: Commit the domain parser fix**

Run:

```bash
git add bioagent/pipeline/domains.py tests/test_domain_parsing.py
git commit -m "fix: parse descriptionless hmmer domtblout domains"
```

Expected result: one commit containing only the domain parser threshold and domain parser tests.

## Task 5: Red Test For IQ-TREE Disabled Message

**Files:**
- Modify: `tests/test_phylogeny_hmm_pack.py`
- Test command: `python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_iqtree_controller_distinguishes_disabled_from_missing_binary -q`

- [ ] **Step 1: Replace the current missing-binary test with explicit message coverage**

In `tests/test_phylogeny_hmm_pack.py`, replace `test_iqtree_controller_rejects_missing_binary_and_too_few_taxa` with this method:

```python
    def test_iqtree_controller_distinguishes_disabled_from_missing_binary(self) -> None:
        module = importlib.import_module("bioagent.integrations.iqtree")
        settings_module = importlib.import_module("bioagent.config")

        with self.assertRaisesRegex(module.IqtreeUnavailableError, "disabled in settings"):
            module.IqtreeController(settings_module.IqtreeSettings(enabled=False)).run(ALIGNMENT_FASTA)

        with patch("bioagent.integrations.iqtree.shutil.which", return_value=None):
            with self.assertRaisesRegex(module.IqtreeUnavailableError, "binary not found in PATH"):
                module.IqtreeController(settings_module.IqtreeSettings()).run(ALIGNMENT_FASTA)

        with patch("bioagent.integrations.iqtree.shutil.which", return_value="/usr/bin/iqtree3"):
            with self.assertRaises(module.IqtreePrerequisiteError):
                module.IqtreeController(settings_module.IqtreeSettings()).run(">a\nAAAA\n>b\nAAAA\n")
```

- [ ] **Step 2: Verify the test fails for the intended reason**

Run:

```bash
python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_iqtree_controller_distinguishes_disabled_from_missing_binary -q
```

Expected output before implementation:

```text
F                                                                        [100%]
Regex didn't match: 'disabled in settings' not found in 'IQ-TREE binary not found in PATH.'
```

If the too-few-taxa assertion fails, restore the original third block exactly as shown above before editing implementation.

## Task 6: Implement IQ-TREE Disabled Message

**Files:**
- Modify: `bioagent/integrations/iqtree.py`
- Test command: `python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_iqtree_controller_distinguishes_disabled_from_missing_binary -q`

- [ ] **Step 1: Change only the disabled-settings error message**

Replace:

```python
        if not self.settings.enabled:
            raise IqtreeUnavailableError("IQ-TREE binary not found in PATH.")
```

with:

```python
        if not self.settings.enabled:
            raise IqtreeUnavailableError("IQ-TREE is disabled in settings.")
```

Do not change `available()`, `resolve_binary()`, minimum taxa validation, subprocess invocation, or tree parsing.

- [ ] **Step 2: Verify the IQ-TREE message test passes**

Run:

```bash
python3 -m pytest tests/test_phylogeny_hmm_pack.py::PhylogenyHmmControllerTests::test_iqtree_controller_distinguishes_disabled_from_missing_binary -q
```

Expected output:

```text
.                                                                        [100%]
1 passed
```

- [ ] **Step 3: Commit the IQ-TREE message fix**

Run:

```bash
git add bioagent/integrations/iqtree.py tests/test_phylogeny_hmm_pack.py
git commit -m "fix: distinguish disabled iqtree from missing binary"
```

Expected result: one commit containing only the IQ-TREE message change and its test.

## Task 7: Final Verification

**Files:**
- Verify: `bioagent/integrations/hmmer_profile.py`
- Verify: `bioagent/pipeline/domains.py`
- Verify: `bioagent/integrations/iqtree.py`
- Verify: `tests/test_phylogeny_hmm_pack.py`
- Verify: `tests/test_domain_parsing.py`

- [ ] **Step 1: Run focused parser and IQ-TREE tests**

Run:

```bash
python3 -m pytest tests/test_phylogeny_hmm_pack.py tests/test_domain_parsing.py -q
```

Expected output:

```text
...........                                                              [100%]
11 passed
```

Any failure must be investigated before completion.

- [ ] **Step 2: Run pyflakes on touched production and test files**

Run:

```bash
python3 -m pyflakes bioagent/integrations/hmmer_profile.py bioagent/pipeline/domains.py bioagent/integrations/iqtree.py tests/test_phylogeny_hmm_pack.py tests/test_domain_parsing.py
```

Expected output:

```text

```

Expected exit code: `0`.

- [ ] **Step 3: Inspect the final diff**

Run:

```bash
git diff --stat HEAD~3..HEAD
git diff HEAD~3..HEAD -- bioagent/integrations/hmmer_profile.py bioagent/pipeline/domains.py bioagent/integrations/iqtree.py tests/test_phylogeny_hmm_pack.py tests/test_domain_parsing.py
```

Expected diff contents:

- `hmmer_profile.py`: exactly one threshold change, `19` to `18`.
- `domains.py`: exactly one threshold change, `23` to `22`.
- `iqtree.py`: exactly one disabled-settings message change.
- `tests/test_phylogeny_hmm_pack.py`: one new `parse_tblout` regression and one renamed/expanded IQ-TREE unavailable test.
- `tests/test_domain_parsing.py`: new focused parser test file.

- [ ] **Step 4: Confirm unrelated pyflakes findings remain out of scope**

Run:

```bash
python3 -m pyflakes bioagent tests
```

Expected result: command may still exit `1` due pre-existing unrelated pyflakes findings recorded in the Evidence Ledger. New findings in the touched files are not acceptable.

- [ ] **Step 5: Confirm working tree contains only intended changes**

Run:

```bash
git status --short
```

Expected output after the three commits:

```text

```

If executing without commits, expected output is limited to:

```text
 M bioagent/integrations/hmmer_profile.py
 M bioagent/pipeline/domains.py
 M bioagent/integrations/iqtree.py
 M tests/test_phylogeny_hmm_pack.py
?? tests/test_domain_parsing.py
```

No other files are part of this plan.

## Acceptance Criteria

- A `tblout` row with exactly 18 columns parses into one `ProfileHmmHit`.
- A `tblout` row with a multiword description continues to parse into one `ProfileHmmHit` with the joined description.
- A malformed `tblout` row with fewer than 18 columns is skipped.
- A `domtblout` row with exactly 22 columns parses into one `DomainAnnotation`.
- A `domtblout` row with a multiword description continues to parse into one `DomainAnnotation` with the joined description.
- A malformed `domtblout` row with fewer than 22 columns is skipped.
- `IqtreeController(IqtreeSettings(enabled=False)).run(...)` raises `IqtreeUnavailableError("IQ-TREE is disabled in settings.")`.
- `IqtreeController(IqtreeSettings(enabled=True)).run(...)` with no resolvable binary still raises `IqtreeUnavailableError("IQ-TREE binary not found in PATH.")`.
- Focused pytest command passes:

  ```bash
  python3 -m pytest tests/test_phylogeny_hmm_pack.py tests/test_domain_parsing.py -q
  ```

- Focused pyflakes command exits `0`:

  ```bash
  python3 -m pyflakes bioagent/integrations/hmmer_profile.py bioagent/pipeline/domains.py bioagent/integrations/iqtree.py tests/test_phylogeny_hmm_pack.py tests/test_domain_parsing.py
  ```

## Self-Review

Spec coverage:

- High parser finding: covered by Tasks 1 and 2.
- Medium domain parser finding: covered by Tasks 3 and 4.
- Low IQ-TREE message finding: covered by Tasks 5 and 6.
- Low dead-code/unused-import finding: explicitly excluded in Fixed Scope, with evidence that current pyflakes output extends beyond this parser/IQ-TREE change.

Placeholder scan:

- No placeholder markers or unspecified error-handling instructions remain in this plan.
- Every code-edit step includes exact code to add or replace.
- Every verification step includes exact commands and expected outcomes.

Type and name consistency:

- `ProfileHmmHit` field assertions match [bioagent/models.py](../bioagent/models.py:173).
- `DomainAnnotation` field assertions match [bioagent/models.py](../bioagent/models.py:116).
- `IqtreeUnavailableError`, `IqtreeController`, and `IqtreeSettings` names match [bioagent/integrations/iqtree.py](../bioagent/integrations/iqtree.py:17) and [bioagent/config.py](../bioagent/config.py:235).
