# Godsgate hosted-tool availability ledger

Audit date: 2026-07-21. Production policy is `remote_only` for model inference
and scientific tools. “Ready” requires live reachability, authentication, and
an exact contract; a configured key or catalog entry alone is not enough.

No model weights, model process, scientific binary, or scientific workflow may
execute on the Godsgate host. Local work is limited to orchestration, validation,
polling, parsing, caching, and artifact storage.

## Current result

| Area | Ready now | Conditional | Blocked |
|---|---:|---:|---:|
| Registered Godsgate calls (46) | 23 | 8 | 15 |
| Exact deterministic Galaxy operations (10) | 9 live-visible; 5 workload-smoked | 4 visible/not workload-smoked | 1 missing exact contract |
| Hosted model operations | Biohub ESMC/ESMFold2 and NVIDIA Boltz-2 workload-smoked; AlphaFold DB public lookup | OpenFold3 provider HTTP 500 | BioLib removed; Modal workers missing by explicit user choice |
| Provider relays | 35/37 live on latest probe | eggNOG is routed but undeployed; Superfamily TLS handshake timed out | 0 local fallbacks |

Live audit evidence:

- Galaxy `usegalaxy.org` is reachable and authenticated as the configured
  `godsgate` account. Its rotated credential is loaded only from the protected
  environment file.
- Exact Galaxy contracts are live-visible for BLASTN/P/X/TBLASTN, MAFFT,
  IQ-TREE, HMMER hmmbuild/hmmsearch, and InterProScan/Pfam.
- MAFFT, IQ-TREE, HMMER hmmbuild/hmmsearch, and InterProScan/Pfam passed
  end-to-end hosted artifact smokes. The final InterPro fixture returned a
  non-empty parsed domain table.
- No exact GeneRax tool was found, so reconciliation fails closed.
- Biohub ESMC embedding and ESMFold2 structure workloads both passed against the
  hosted API. No model ran locally.
- NVIDIA Boltz-2 completed a hosted workload. OpenFold3 now sends NVIDIA's
  required query-only MSA but the provider returned HTTP 500 on two valid
  requests. Evo 2 generation is not substituted for a scientifically different
  variant-scoring contract.
- BioLib was removed from the supported runtime. DeepTMHMM's hosted job lost its
  uploaded FASTA path, and SignalP returned no parseable prediction despite a
  fresh credential. The credential and SDK are no longer loaded by Godsgate.
- Modal was intentionally disabled and received no request.
- The latest connector probe returned 35 healthy endpoints; Superfamily timed
  out during TLS and eggNOG's direct endpoint failed. eggNOG is routed to the
  undeployed managed relay rather than a local fallback.
- The Hermes bridge is not currently running; a supervised user service is
  included at `deploy/systemd/godsgate-hermes.service`.

## Registered tool calls (46/46)

| Tool call | State | Hosted route / exact blocker |
|---|---|---|
| `get_hosted_setup_status` | Ready | Secret-free onboarding metadata; no network workload. |
| `search_literature` | Ready | PubMed, Europe PMC, Crossref, OpenAlex, bioRxiv/medRxiv APIs. |
| `search_databases` | Conditional | Public APIs work; eggNOG/NONCODE require the Modal connector relay. |
| `discover_public_datasets` | Ready | Public archive/API discovery. |
| `stage_public_dataset` | Conditional | Requires a resolved candidate with downloadable files. |
| `resolve_pipeline_inputs` | Conditional | Requires a candidate matching an exact Galaxy input contract. |
| `list_galaxy_workflows` | Ready | Authenticated Galaxy API. |
| `discover_galaxy_workflows` | Ready | Authenticated Galaxy catalog discovery. |
| `discover_galaxy_capabilities` | Ready | Authenticated tool/workflow metadata discovery. |
| `plan_galaxy_execution` | Ready | Deterministic local planning only; execution remains contract-gated. |
| `validate_galaxy_capability_plan` | Ready | Deterministic validation only. |
| `validate_galaxy_workflow_registry` | Ready | Live Galaxy visibility validation. |
| `list_galaxy_tools` | Ready | Authenticated registry listing. |
| `validate_galaxy_tool_registry` | Ready | Live exact-tool validation. |
| `read_source` | Ready | Hosted HTTP source retrieval with bounded validation. |
| `fetch_ncbi_data` | Ready | NCBI/UniProt/Ensembl hosted APIs. |
| `run_blast` | Conditional | Four exact Galaxy wrappers are live-visible; workload smoke still required. |
| `run_alignment` | Conditional | MAFFT passed; Clustal Omega explicitly blocks because no exact hosted contract is promoted. |
| `run_phylogeny` | Ready | Galaxy IQ-TREE `2.4.0+galaxy2`; workload-smoked. |
| `build_profile_hmm` | Ready | Galaxy HMMER `3.4+galaxy0`; hmmbuild and hmmsearch workload-smoked. |
| `reconcile_gene_tree` | Blocked | No exact GeneRax Galaxy tool or trusted imported workflow found. |
| `fetch_alphafold_structure` | Ready | AlphaFold DB public API. |
| `predict_variant_effect` | Blocked | Modal AlphaMissense worker URL/proxy auth/deployment missing. |
| `predict_membrane_topology` | Blocked | No supported hosted provider; BioLib was removed after repeated upload-contract failure. |
| `predict_signal_peptide` | Blocked | No supported hosted provider; BioLib was removed after unparseable hosted output. |
| `predict_subcellular_localization` | Blocked | DeepLoc is routed to an undeployed Modal worker; no substitute is selected. |
| `predict_enzyme_function` | Blocked | CLEAN/DeepFRI Modal workers and license acknowledgement missing. |
| `predict_complex_affinity` | Ready | NVIDIA Boltz-2 hosted workload passed. |
| `predict_structure_nim` | Blocked | Corrected OpenFold3 contract reached NVIDIA; the hosted service returned HTTP 500 twice. |
| `score_genomic_variant` | Blocked | No approved Evo 2 variant-delta scoring contract; generate is not substituted. |
| `predict_protein_structure` | Ready | Biohub ESMFold2 hosted workload passed. |
| `embed_protein_sequence` | Ready | Biohub ESMC hosted workload passed. |
| `fetch_metagenomic_structure` | Blocked | ESM Atlas route is implemented but disabled in active configuration. |
| `predict_complex_local` | Blocked | Compatibility name routes only to Modal Boltz-2/Chai-1; gateway is absent. |
| `design_protein_backbone` | Blocked | Modal RFdiffusion worker absent; safety acknowledgement remains required. |
| `design_protein_sequence` | Blocked | Modal ProteinMPNN worker absent; safety acknowledgement remains required. |
| `dock_ligand` | Blocked | Modal DiffDock worker absent; safety acknowledgement remains required. |
| `predict_complex_alphafold3` | Blocked | User-licensed Modal AF3 worker, private weights, terms, and proxy auth missing. |
| `run_structure_search` | Conditional | Official hosted Foldseek Search API route; workload not smoke-tested here. |
| `annotate_domains` | Ready | Galaxy InterProScan/Pfam executed successfully with a non-empty parsed domain result; empty no-hit output is also valid. |
| `summarize_function` | Blocked | Hermes bridge process is currently offline. |
| `route_analysis_workflow` | Ready | Remote-only deterministic routing. |
| `submit_galaxy_job` | Conditional | Authenticated; requires validated inputs and creates remote work. |
| `poll_galaxy_job` | Ready | Authenticated Galaxy polling API. |
| `download_galaxy_artifact` | Conditional | Requires a completed accessible dataset ID. |
| `inspect_galaxy_histories` | Ready | Authenticated Galaxy history API. |

## Hosted backends and alternatives

| Backend | Production route | Current state |
|---|---|---|
| ESMC | Biohub | Ready; hosted workload passed |
| ESMFold2 | Biohub | Ready; hosted workload passed |
| ESMFold v1 | Modal | Worker undeployed |
| ColabFold | Modal | Worker undeployed |
| AlphaMissense | Modal indexed service | Worker undeployed |
| DeepTMHMM | None | BioLib removed; replacement hosted provider required |
| SignalP 6 | None | BioLib removed; replacement hosted provider required |
| DeepLoc 2.1 | Modal | Worker undeployed |
| CLEAN | Modal | Worker/license missing |
| DeepFRI | Modal | Worker/license missing |
| Boltz-2 | NVIDIA hosted endpoint, else Modal | Ready; hosted workload passed |
| OpenFold3 | NVIDIA hosted endpoint, else Modal | Correct contract submitted; provider returned HTTP 500 twice |
| Chai-1 | Modal | Worker undeployed |
| AlphaFold 3 | User-licensed Modal worker | Weights/terms/worker missing |
| RFdiffusion | Modal/NVIDIA NIM worker | Safety gate and worker missing |
| ProteinMPNN | Modal/NVIDIA NIM worker | Safety gate and worker missing |
| DiffDock | Modal/NVIDIA NIM worker | Safety gate and worker missing |
| Evo 2 generation | NVIDIA/Modal | Disabled; not a variant score substitute |
| Evo 2 variant scoring | Modal versioned contract | Scientific contract unapproved |
| GigaTIME | Modal versioned contract target | Worker/contract not implemented |
| Parabricks/DeepVariant | Remote managed workflow target | Worker/contract not implemented |
| ESM Atlas | Public API | Implemented, disabled |
| AlphaFold DB | Public API | Ready |
| Foldseek Search | Public hosted API | Conditional; no workload smoke |

## Exact deterministic scientific contracts

| Operation | Exact hosted contract | Live visible | Workload smoke |
|---|---|---:|---:|
| BLASTN | `ncbi_blastn_wrapper/2.16.0+galaxy0` | Yes | No |
| BLASTP | `ncbi_blastp_wrapper/2.16.0+galaxy0` | Yes | No |
| BLASTX | `ncbi_blastx_wrapper/2.16.0+galaxy0` | Yes | No |
| TBLASTN | `ncbi_tblastn_wrapper/2.16.0+galaxy0` | Yes | No |
| MAFFT | `rbc_mafft/7.526+galaxy2` | Yes | Yes |
| IQ-TREE | `iqtree/2.4.0+galaxy2` | Yes | Yes |
| hmmbuild | `hmmer_hmmbuild/3.4+galaxy0` | Yes | Yes |
| hmmsearch | `hmmer_hmmsearch/3.4+galaxy0` | Yes | Yes |
| InterProScan/Pfam | `interproscan/5.59-91.0+galaxy3` | Yes | Yes; non-empty domain result |
| GeneRax | No exact contract | No | No |
| Clustal Omega | No exact contract | No | No |

The remaining 16 Galaxy registry candidates are not silently promoted. Exact live
visibility is recorded where discovered, but each still needs complete input/output
bindings and its own successful smoke before `runnable=yes`.

## Credential onboarding

Hermes calls `get_hosted_setup_status` when a requested capability returns a
credential, endpoint, or license blocker. It tells the user the provider signup
URL, exact environment-variable names, and protected file path. It never asks for
keys in chat. After the user says `credentials updated`, Hermes calls the setup
tool again; it hot-reloads the protected file, rechecks status, and resumes the
original request. Hosted doctor remains the explicit live-probe command.

Credential file: `~/.config/godsgate/hosted-services.env` (mode `600`).

Supported hosted clients are reproducible from the repository with
`make setup-hosted`. The target creates a dedicated Python 3.12
`.venv-hosted`, syncs `requirements-hosted-models.lock`, and installs Godsgate
itself. The lock contains only lightweight clients: Biohub and NVIDIA use direct
HTTPS, and ESM, PyTorch, CUDA, JAX, weights, and model repositories are absent.
Galaxy's `bioblend` is a core dependency, and BioLib is absent.

Run:

```bash
.venv-hosted/bin/python -m bioagent.cli doctor --hosted --json \
  --env-file "$HOME/.config/godsgate/hosted-services.env"
```
