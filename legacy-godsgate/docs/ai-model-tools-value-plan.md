# AI-Model Tools: Why & How They Help Godsgate

Last researched: 2026-07-03. Companion to `docs/tool-inventory.md`.

**This is a value/rationale plan, not an implementation plan.** It answers two
questions for each AI/ML-model tool in the inventory: *why* should Godsgate add it
(what scientific gap it closes for the preprint mission), and *how* it integrates
without breaking Godsgate's local-first, single-user, honesty-gated design. No file
paths, signatures, or code — those come later, per tool, in `./specs/`.

Every external fact below is perishable (license, API, GPU, version). Re-verify
against the cited source and snapshot into `docs/external-tool-sources.md` before
turning any row into a spec. Sources are listed in §8.

---

## 1. The frame: what Godsgate can already claim, and what it can't

Godsgate's implemented executors today are **classical, deterministic, CPU-friendly**:
BLAST+/DIAMOND (homology), MAFFT/Clustal (alignment), HMMER `hmmscan`/`hmmbuild`
(domains, custom HMMs), IQ-TREE 3 + GeneRax (phylogeny + reconciliation), Foldseek
(structure search), and AlphaFold DB **lookup** (read-only). Everything else is a
read-only evidence connector.

That envelope answers "**what is this sequence similar to, and what family/tree does
it belong to?**" It **cannot** currently answer, with first-party evidence:

| Unanswered question today | The gap |
|---|---|
| What does this protein *do*, when no close homolog exists? | No twilight-zone function assignment (EC/GO). |
| What is its structure, when it's **not** in AlphaFold DB? | No structure *prediction* — only lookup + search. |
| Where does it act — membrane, secreted, which compartment? | No topology/signal-peptide/localization prediction. |
| Does this human variant matter? | No variant-effect prediction. |
| Does A bind B, and how tightly? | No complex/affinity modeling (only read-only interaction DBs). |

The AI-model tools exist to close **these specific gaps** — not to add breadth for its
own sake. A model tool earns a place only if it (a) closes one of these gaps and
(b) survives Godsgate's honesty posture: its output is a **prediction**, and must be
labeled, confidence-typed, and source-traced — never presented as an observation.

## 2. The organizing principle: three integration modes + one gate

Model tools do **not** all integrate the same way. Sorting them by *integration mode*
(not by science) is what keeps Godsgate honest and installable. Every mode maps onto
an existing Godsgate pattern.

**Mode A — Precomputed / lookup evidence.** The model already ran; Godsgate fetches a
result. No local compute, no GPU, no inference cost. Integrates exactly like the
existing read-only connectors and the AlphaFold DB client. *Lowest risk, highest
ROI-per-effort.* → AlphaMissense, AlphaFold DB (done), ESM Atlas.

**Mode B — Hosted-API inference.** The model runs on someone else's GPU; Godsgate
sends a sequence and gets a prediction over HTTP. **No local GPU.** Integrates like a
*credentialed connector* and reuses the existing honest-auth pattern — a missing key
or a 401 is `BLOCKED (auth_required)`, never a silent empty result (the same rule the
literature-connector hardening already enforces). → ESM Forge/biohub API, BioLib DTU
predictors (DeepTMHMM/SignalP/DeepLoc), NVIDIA NIM (Evo 2 / Boltz-2 / OpenFold3),
hosted Chai-1.

**Mode C — Local model execution.** Weights + GPU on the user's box. Heaviest;
**off by default**, capability-gated behind an honest `doctor`/capability-matrix check
(GPU present? weights present? license accepted?). A missing GPU is `BLOCKED`, not a
crash. → Boltz-2, ESMFold2, ColabFold, OpenFold, RFdiffusion/ProteinMPNN.

**The cross-cutting gate — the Shared Evidence Contract.** This is the single most
important piece and it is *why* Godsgate can add generative models without becoming a
hallucination engine. Before **any** model output can support a manuscript claim it
must carry: the model + version, the input, a **native confidence score** (pLDDT/PAE,
predicted-affinity CI, per-residue probability, calibration class), and a
**claim-tier**: `observed` (never — models don't observe) vs `predicted-high-conf` vs
`predicted-low-conf` vs `hypothesis-only`. The honest preprint gate already blocks
unsupported claims; the evidence contract is what lets a *prediction* pass as a
clearly-labeled prediction and blocks it from masquerading as a measured fact. **No
model tool ships before this contract exists.** (`docs/tool-inventory.md` L165, L212.)

## 3. Tier 1 — precomputed evidence (do first: highest ROI, lowest risk)

These give real new scientific reach with **no GPU, no inference, permissive license**,
and integrate like existing connectors. Best first moves.

- **AlphaMissense** — closes the *variant-effect* gap for human missense variants.
  Predictions for all ~216M possible human amino-acid substitutions are **precomputed**
  and released **CC-BY 4.0** (Zenodo). Pure lookup keyed by protein/position. *Why it
  helps:* any human gene/variant question gains pathogenicity evidence Godsgate cannot
  produce today, at zero compute. *Honesty:* non-clinical, human-only — the tool card
  must state this, and outputs are `predicted`, never diagnostic.
- **AlphaFold DB** — *already implemented* as lookup; keep as the structure-evidence
  default and the reference model for how a model tool should behave (fetch + pLDDT/PAE
  confidence, no local prediction).
- **ESM Atlas** — metagenomic predicted structures for proteins absent from AFDB.
  *Why it helps:* extends structure evidence into the metagenomic dark matter. *Caveat:*
  the inventory already flags its public API as flaky (`tool-inventory.md` L203) — treat
  as a best-effort lookup behind a fail-closed check, not a load-bearing route.

## 4. Tier 2 — hosted-API predictors (high ROI, no local GPU)

Real predictive capability with **no GPU on the user's machine**, integrated as
credentialed connectors with honest auth-gating. This is the sweet spot for a
single-user local tool that still wants frontier-model reach.

- **Protein-feature pack — DeepTMHMM (topology), SignalP 6.0 (signal peptide /
  secretion), DeepLoc 2.1 (subcellular localization).** Closes the *mechanism/location*
  gap. *Why it helps:* turns "here's a domain hit" into "membrane protein, N-out
  topology, secreted, localizes to X" — the mechanistic sentences a preprint actually
  needs. All three are protein-language-model based and reachable via DTU/BioLib.
  *Honesty/license reality:* **free for academic/non-commercial; commercial needs a
  BioLib license.** This must be surfaced as a license gate in the tool card
  (`tool-inventory.md` L147–149), and Godsgate must not run them commercially without it.
- **ESM C / ESM3 embeddings (EvolutionaryScale Forge / biohub.ai API).** Closes the
  *twilight-zone homology & representation* gap. *Why it helps:* embeddings power
  remote-homology detection and function transfer where BLAST/DIAMOND find nothing;
  ESM3 can also propose sequence/structure/function jointly (hypothesis tier only).
  *Reality:* **free non-commercial API for academics** (Forge, now biohub.ai);
  ESM C 300M is downloadable under the Cambrian Open License. Commercial use of ESM3
  requires contacting EvolutionaryScale. Integrate API-first (Mode B); local weights
  are a later Mode-C option.
- **NVIDIA BioNeMo NIM — Evo 2, Boltz-2, OpenFold3 (hosted at build.nvidia.com).**
  *Why it helps:* this is **the same model layer Claude Science uses**, reachable by
  any agent with an NGC key — so Godsgate can offer folding, complex prediction, and
  genomic foundation-model evidence **without owning a GPU cluster**, then apply its own
  honesty gate on top. *Reality:* hosted NIMs need an NGC API key (auth-gated, Mode B);
  the same microservices can later be self-hosted (Mode C). This is the highest-leverage
  way to reach parity on *capability* while differentiating on *honesty*.

## 5. Tier 3 — local/heavier model execution (real value, gated, opt-in)

Genuine capability, but GPU/weights/license make them opt-in and capability-gated.
Add after Tiers 1–2 and only behind the evidence contract.

- **Boltz-2 (complex structure + binding affinity).** Closes the *does-A-bind-B* gap
  with a predicted structure **and** an affinity estimate. *Why it now:* **MIT license,
  academic + commercial**, ~1000× faster than FEP at comparable accuracy on FEP+ — the
  cleanest first complex predictor. *Reality:* GPU-heavy at scale; available both as a
  hosted NIM (Mode B, do this first) and open weights (Mode C). Affinity output must
  carry its confidence interval and stay `predicted`, never a therapeutic claim.
- **Chai-1 / Chai-1r (AF3-level complexes).** *Why it helps:* AF3-class complex/ligand/
  nucleic-acid prediction with **permissive terms** (Chai-1 free including commercial;
  Chai-1r fully open) — unlike AF3 itself. A strong Mode-B/Mode-C alternative to Boltz-2.
- **ESMFold2 / ColabFold / OpenFold3 (single-sequence & MSA folding).** Closes the
  *structure-when-not-in-AFDB* gap so a novel sequence can be folded, then Foldseek-
  searched (chains into an executor Godsgate already has). *Reality:* GPU; ESMFold2 is
  fastest single-sequence, ColabFold needs an MSA, OpenFold3 is available as a NIM.
  Keep AFDB lookup as the default; predict only when lookup misses.
- **CLEAN / DeepFRI (EC/GO function prediction).** Closes the *function-without-homology*
  gap via learned representations / graph nets. *Why it helps:* assigns EC numbers / GO
  terms when homology is silent — the single most common preprint dead-end. CPU-tolerable
  (DeepFRI ~seconds/protein). Newer methods now beat both on benchmarks, so re-verify the
  best-in-class before committing (CLEAN 2.0 landed 2025; EC-LMGraph and ESMC-SAE methods
  reportedly outperform). Function claims stay `predicted` with the model's own score.

## 6. Tier 4 — hypothesis-generation & specialty (narrow value, hard gates)

Real but narrow; each carries a safety, license, or scope-creep cost that can *dilute*
Godsgate's honesty brand if mishandled. Add last, or not at all, and only as explicitly
labeled **hypothesis**, never evidence.

- **RFdiffusion / ProteinMPNN / DiffDock (design & docking).** *Value:* de-novo design
  and docking *hypotheses*. *Cost:* biosecurity/safety review is mandatory; outputs are
  `hypothesis-only` and must ship with explicit non-validation language. Only worth it if
  Godsgate wants a "design mode" distinct from its evidence mission.
- **AlphaFold 3 (weights).** *Why it's gated last:* weights are **request-only and
  non-commercial-only** — the most restrictive terms of any folding model. Prefer
  Boltz-2 / Chai-1 / OpenFold3-NIM, which reach similar capability with usable licenses.
- **GigaTIME (pathology imaging), NVIDIA Parabricks / DeepVariant (variant calling),
  Evo 2 beyond lookup.** Off-mission for a preprint automator; each opens a new data
  modality (imaging, raw reads) with its own EULA and infra. Track only.

## 7. Why this makes Godsgate *more capable without less honest* (the Claude Science line)

Claude Science reaches these same models (BioNeMo: Evo 2, Boltz-2, OpenFold3) through a
frontier generalist agent. Godsgate should **not** try to out-breadth that. The
differentiated value of adding model tools *the Godsgate way* is:

1. **Every prediction is a typed, scored, source-traced evidence-contract row** — not a
   sentence a chat model wrote. A reviewer can see "predicted, pLDDT 62, low-confidence"
   vs "measured." That is the honesty gate discussed in the differentiation analysis,
   applied to model outputs.
2. **API-first (Modes A/B) keeps Godsgate installable and often GPU-free**, and the
   hosted-NIM path reaches frontier capability without owning hardware — while the
   local-execution option (Mode C) preserves the air-gap story for users who need it.
3. **Honest gating is uniform**: a missing NGC/Forge key, an unaccepted license, or a
   missing GPU is `BLOCKED` with a shortest-path-to-unblock — the *same* legibility
   Godsgate already gives for Galaxy and BLAST. No model tool ever silently degrades or
   silently fabricates.

The net: model tools raise Godsgate's scientific ceiling into function, structure,
localization, variants, and complexes, while the evidence contract guarantees they can
never raise its **claim** ceiling above what the confidence actually supports.

## 8. Prioritized value order (do-this-because)

1. **Shared Evidence Contract** — prerequisite; unlocks *all* model tiers honestly.
2. **AlphaMissense** (Tier 1) — biggest new capability per unit effort; CC-BY, pure lookup.
3. **Protein-feature pack: DeepTMHMM / SignalP / DeepLoc** (Tier 2) — the mechanistic
   sentences preprints need; hosted, license-gated.
4. **CLEAN or its current best-in-class** (Tier 3, CPU) — closes the #1 dead-end
   (function without homology).
5. **BioNeMo NIM (Boltz-2 first, then OpenFold3/Evo 2)** (Tier 2 hosted → Tier 3 local) —
   frontier structure/complex reach without a GPU cluster; Claude-Science parity on
   capability, Godsgate-native on honesty.
6. **ESMFold2 / ColabFold** (Tier 3) — fold-then-Foldseek for novel sequences.
7. Everything in Tier 4 — only if a deliberate design/imaging/variant mode is chosen.

## 9. Sources (re-verify before spec; snapshot into docs/external-tool-sources.md)

- ESM3 / ESM C license & Forge/biohub API — https://github.com/evolutionaryscale/esm ,
  https://www.evolutionaryscale.ai/policies/cambrian-open-license-agreement
- Boltz-2 (MIT, structure+affinity) — https://boltz.bio/boltz2 ,
  https://github.com/jwohlwend/boltz , https://build.nvidia.com/mit/boltz2/modelcard
- AlphaMissense (CC-BY precomputed) — https://www.science.org/doi/10.1126/science.adg7492 ,
  https://github.com/google-deepmind/alphamissense
- DeepTMHMM / SignalP 6.0 / DeepLoc 2.1 (BioLib/DTU, academic-free) —
  https://dtu.biolib.com/DeepTMHMM , https://services.healthtech.dtu.dk/services/SignalP-6.0/ ,
  https://services.healthtech.dtu.dk/services/DeepLoc-2.1/
- CLEAN / DeepFRI (EC/GO function) — https://github.com/tttianhao/CLEAN ,
  https://github.com/flatironinstitute/DeepFRI
- Chai-1 / Chai-1r license — https://github.com/chaidiscovery/chai-lab
- AlphaFold 3 weights terms — https://github.com/google-deepmind/alphafold3/blob/main/WEIGHTS_TERMS_OF_USE.md
- NVIDIA BioNeMo NIM (Evo 2 / Boltz-2 / OpenFold3, hosted) — https://build.nvidia.com/explore/biology ,
  https://docs.nvidia.com/nim/bionemo/openfold3/latest/overview.html ,
  https://github.com/NVIDIA-BioNeMo/bionemo-agent-toolkit
- RFdiffusion / ProteinMPNN (design, safety-gated) — https://github.com/RosettaCommons/RFdiffusion ,
  https://github.com/dauparas/ProteinMPNN
