# Hermes + local Qwen + Godsgate paper pipeline implementation plan

> For Hermes: use subagent-driven-development skill to implement this plan task-by-task.

Goal: Run Godsgate from Hermes using a local Ollama-hosted Qwen model to power Hermes itself, execute a bioinformatics workflow with heavy preference for internet tools and external platforms like Galaxy over handwritten code, and produce a submission-ready research package including manuscript, supplements, provenance, and code.

Architecture: Keep Hermes as the top-level autonomous orchestrator, use local Ollama only to power Hermes reasoning/writing, keep Godsgate as the domain pipeline/controller invoked by Hermes, and add a reproducible run-packaging layer that emits a self-contained submission bundle. Prefer browser/web/Galaxy/API actions for analysis steps where possible, and reserve custom code for orchestration, validation, packaging, and glue.

Tech stack: Hermes Agent, local Ollama, Qwen 3.6 model, Godsgate (Python), Galaxy web/API integration, BLAST/HMMER/alignment tools where needed, GitHub, JSON/Markdown/HTML/IPYNB outputs.

---

## Current verified state

- Repo exists at `/home/neil/VSproj/godsgate`.
- Local Ollama is installed and currently has:
  - `qwen3.6:35b-a3b`
  - `qwen3.6:27b`
  - `qwen3:14b`
  - `nomic-embed-text:v1.5`
- Godsgate currently points to `qwen2.5:14b-instruct` in:
  - `configs/system.toml`
  - `configs/system.example.toml`
  - `configs/hermes_workflow.yaml`
- Godsgate currently supports only a narrow internal tool surface:
  - `fetch_ncbi_data`
  - `run_blast`
  - `run_alignment`
  - `annotate_domains`
  - `summarize_function`
- No Galaxy integration was found in the current repo.
- The current report layer writes `report.md`, `report.json`, optional `report.html`, and optional `report.ipynb`; it does not yet produce a submission-ready manuscript package or a single upload artifact.
- The repo is not currently runnable in this environment because `PyYAML` is missing. Verified by `python3 -m bioagent.cli doctor ...` failing with `ModuleNotFoundError: No module named 'yaml'`.

## Non-negotiable gaps between your intent and the current repo

1. Hermes is not yet configured to use local Ollama as its main model.
2. Godsgate is not yet wired to prefer Galaxy/browser/web workflows.
3. There is no manuscript-generation system tied to your writing style.
4. There is no packaging layer that outputs one submission-ready bundle.
5. There is no validation gate that proves the full run is actually submission-ready.

---

## Task 1: Lock the target runtime architecture

Objective: Make the intended control flow explicit before implementation.

Files:
- Create/modify: `docs/plans/2026-04-29-hermes-qwen-godsgate-paper-plan.md`
- Create later: `docs/architecture/runtime-flow.md`

Step 1: Freeze the execution chain
- Hermes = autonomous orchestrator
- Ollama/Qwen = Hermes reasoning model
- Godsgate = bioinformatics workflow/controller
- Galaxy/web/browser = preferred execution surface for external analysis when available
- GitHub repo output = final archival target

Step 2: Freeze the output contract
Required final outputs should be:
- `manuscript/main.md` or `main.tex`
- `supplement/` directory
- `figures/`
- `tables/`
- `data/processed/`
- `provenance/run_manifest.json`
- `provenance/tool_log.jsonl`
- `environment/requirements.txt` and/or lockfiles
- `README.md`
- one self-contained bundle file such as `submission_bundle.zip` or `submission_bundle.html`

Step 3: Freeze the acceptance bar
A run is complete only if:
- all pipeline stages finish or are explicitly marked unavailable
- every claim in the manuscript traces to stored evidence
- every figure/table is reproducible from saved artifacts
- GitHub upload directory is complete
- final manuscript is in your writing style

Verification:
- Human-readable architecture doc exists
- final output contract is written down and testable

---

## Task 2: Configure Hermes to use local Ollama/Qwen

Objective: Make Hermes itself run on the local Qwen model instead of the current hosted model.

Files:
- Modify: `~/.hermes/config.yaml`
- Possibly document in: `docs/setup/hermes-local-ollama.md`

Step 1: Switch Hermes to the local custom endpoint flow
Target shape:
- provider: custom
- base URL: `http://127.0.0.1:11434/v1`
- model: one of the installed models, likely `qwen3.6:27b` or `qwen3.6:35b-a3b`

Step 2: Validate that the chosen model can do tool use reliably in Hermes
- run `hermes doctor`
- run a short tool-calling smoke test in a fresh session
- verify terminal, file, and web tools are callable

Step 3: Decide the model split
Recommended split:
- Hermes primary orchestrator: `qwen3.6:35b-a3b` if stable/fast enough
- fallback/cheaper iteration model: `qwen3.6:27b` or `qwen3:14b`

Verification:
- Hermes session starts using local Ollama
- Hermes successfully performs at least one web action and one file action under local Qwen

---

## Task 3: Make Godsgate runnable locally

Objective: Get the current repo into a clean, testable state before adding features.

Files:
- Modify: `pyproject.toml`
- Create/modify: `requirements.txt` or `uv.lock`/equivalent
- Possibly create: `docs/setup/godsgate-local-dev.md`

Step 1: Fix missing dependencies
Minimum verified blocker now:
- add/install `PyYAML`

Step 2: Run the current validation path
- `python3 -m bioagent.cli doctor --agent hermes --config configs/system.toml`
- `python3 -m bioagent.cli quickstart --agent hermes --config configs/system.toml`
- existing tests

Step 3: Record all missing bioinformatics binaries/datasets
Expected likely gaps:
- BLAST executables
- local BLAST databases (`nt`, `nr`)
- HMMER / `hmmscan`
- Pfam-A database and hmmpress indices
- MAFFT or Clustal Omega

Verification:
- doctor runs without import errors
- current failing environment checks are enumerated precisely

---

## Task 4: Point Godsgate at Qwen 3.6

Objective: Align Godsgate’s own Ollama usage with the installed local models.

Files:
- Modify: `configs/system.toml`
- Modify: `configs/system.example.toml`
- Modify: `configs/hermes_workflow.yaml`

Step 1: Replace `qwen2.5:14b-instruct`
Use an actually installed model such as:
- `qwen3.6:27b`, or
- `qwen3.6:35b-a3b`

Step 2: Add model-selection docs
Document which model is preferred for:
- long autonomous runs
- cheap retries
- final manuscript drafting

Step 3: Add a smoke test
- query Ollama tags
- run a tiny inference call through the Godsgate inference layer

Verification:
- Godsgate can reach Ollama and receive a structured inference response

---

## Task 5: Add Galaxy-first and web-first execution paths

Objective: Make the agent use online tools and platforms where possible instead of generating code or forcing local execution.

Files:
- Create: `bioagent/integrations/galaxy.py`
- Create: `bioagent/integrations/web_tasks.py`
- Modify: `bioagent/tools/registry.py`
- Modify: `configs/hermes_workflow.yaml`
- Create: `docs/integrations/galaxy.md`

Step 1: Decide the integration mode
Possible modes:
- browser automation against Galaxy UI
- Galaxy API client using BioBlend or direct HTTP
- hybrid: API first, browser fallback

Preferred path:
- Galaxy API first for reproducibility
- browser fallback only where API coverage is missing

Step 2: Add tool specs for external execution
Likely new tools:
- `search_literature`
- `query_uniprot`
- `query_ncbi`
- `submit_galaxy_job`
- `poll_galaxy_job`
- `download_galaxy_artifact`
- `record_citation`
- `capture_method_step`

Step 3: Update workflow policy
Change the workflow from simple retrieval/search/report to something like:
- remote evidence gathering
- remote analysis submission where available
- artifact download
- synthesis
- manuscript assembly

Verification:
- manifest includes Galaxy/web-facing tools
- at least one end-to-end external task runs and stores provenance

---

## Task 6: Add provenance and evidence capture

Objective: Ensure every scientific claim can be audited and reproduced.

Files:
- Create: `bioagent/provenance.py`
- Modify: `bioagent/pipeline/reporting.py`
- Create: `bioagent/models/provenance.py` or equivalent
- Create: `docs/provenance.md`

Step 1: Capture raw evidence
For every step store:
- input parameters
- tool/provider used
- timestamps
- URLs / accession IDs / job IDs
- downloaded artifact paths
- exact prompts used for LLM synthesis where relevant

Step 2: Create a manifest
Required artifacts:
- `run_manifest.json`
- `tool_log.jsonl`
- `citations.bib` or `references.json`
- `claim_support_map.json`

Step 3: Connect provenance to reporting
Every report section should cite the evidence objects it depends on.

Verification:
- a manuscript claim can be traced backward to a specific evidence record

---

## Task 7: Build manuscript generation, supplements, and bundle packaging

Objective: Produce a full-length paper package instead of a short function report.

Files:
- Create: `bioagent/pipeline/manuscript.py`
- Create: `bioagent/pipeline/supplement.py`
- Create: `bioagent/pipeline/package.py`
- Modify: `bioagent/cli.py`
- Modify: `bioagent/pipeline/reporting.py`
- Create: `templates/manuscript/`

Step 1: Expand output schema
New outputs should include:
- abstract
- introduction
- methods
- results
- discussion
- limitations
- references
- supplement

Step 2: Add figure/table generation hooks
Even if figures start simple, the pipeline should reserve stable paths and metadata for:
- figure legends
- table captions
- source data

Step 3: Create the single upload artifact
Recommended artifact:
- `outputs/<run-id>/submission_bundle.zip`

Possible alternative:
- a self-contained `submission_bundle.html` embedding manuscript + JSON + links

Verification:
- one command produces manuscript files plus one final bundle file

---

## Task 8: Learn and apply your writing style

Objective: Make the final manuscript sound like you, not like generic model prose.

Files:
- Create: `data/style_corpus/`
- Create: `bioagent/pipeline/style.py`
- Create: `docs/style-guide.md`

Step 1: Collect style exemplars
Need from user:
- prior papers, notes, grant text, docs, or emails you want imitated
- at least 3-5 representative samples is preferable

Step 2: Build a style profile
Store measurable features:
- sentence length
- preferred section tone
- hedging strength
- citation phrasing
- typical paragraph density

Step 3: Add style-constrained drafting and review
Pipeline should do:
- draft in neutral scientific style
- rewrite toward your style profile
- run anti-generic pass
- preserve factual content

Verification:
- side-by-side comparison shows style alignment without evidence drift

---

## Task 9: Add submission-readiness gates

Objective: Prevent a “finished” run from being declared done when it is still incomplete.

Files:
- Create: `bioagent/validation/submission.py`
- Modify: `bioagent/cli.py`
- Create: `tests/test_submission_readiness.py`

Step 1: Add required checks
Examples:
- all required manuscript sections present
- all cited artifacts exist
- all figures/tables have captions
- provenance manifest complete
- bundle file exists
- GitHub upload directory complete

Step 2: Add a final checklist report
Create something like:
- `submission_readiness.json`
- `submission_readiness.md`

Verification:
- the pipeline exits non-success if the package is missing required pieces

---

## Task 10: Add GitHub-ready repository packaging

Objective: Make the final output easy to upload/publish without manual cleanup.

Files:
- Create: `bioagent/pipeline/github_export.py`
- Create: `templates/github/README.md.j2` or plain template
- Modify: `bioagent/cli.py`

Step 1: Define export layout
Suggested layout:
- `release/<run-id>/repo/`
- `release/<run-id>/submission_bundle.zip`

Step 2: Include reproducibility metadata
- config used
- model used
- runtime info
- dataset references
- tool versions

Step 3: Add one-shot export command
Example future command:
- `python3 -m bioagent.cli run ... --export github --report-format md,json,html,ipynb`

Verification:
- export folder can be committed directly with minimal manual edits

---

## Recommended execution order

1. Make repo runnable
2. Switch Hermes to local Ollama/Qwen
3. Point Godsgate to installed Qwen 3.6 model
4. Validate current local pipeline
5. Add Galaxy/web integrations
6. Add provenance capture
7. Add manuscript and supplement generation
8. Add style adaptation
9. Add submission-readiness gates
10. Add final GitHub export + single-file bundle

---

## What you still need to provide

These inputs are required and cannot be guessed reliably:

1. Writing-style samples
2. Target paper format
   - journal/conference/preprint?
   - Markdown, LaTeX, or both?
3. Preferred final bundle type
   - zip, tarball, single HTML, or another format
4. Galaxy details
   - which Galaxy instance?
   - login/API key?
   - whether browser automation is acceptable if API coverage is incomplete
5. Bioinformatics scope
   - one gene/sequence at a time, or batch studies?
   - which organism families and databases matter most?
6. Submission standard
   - “ready to submit” means what exact target?

---

## Immediate next actions

1. Install missing Python dependencies so Godsgate can run.
2. Reconfigure Hermes to local Ollama via `http://127.0.0.1:11434/v1`.
3. Change Godsgate config from `qwen2.5:14b-instruct` to an installed `qwen3.6:*` model.
4. Run doctor/tests and capture the real environment gaps.
5. Add Galaxy/web integration design before touching the manuscript layer.

---

## Bottom line

This plan is feasible, but not with the repo in its current state.

The shortest honest summary is:
- local Qwen is available now
- Hermes is not yet switched to it
- Godsgate is not yet runnable here
- Galaxy/web-first behavior does not yet exist
- manuscript/submission packaging does not yet exist
- your writing style cannot be reproduced yet without samples

Once those gaps are closed, the system can be built into the workflow you want.
