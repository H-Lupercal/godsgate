# Alpha-globin Godsgate run failure investigation

Status: Concluded on available evidence

## Hand-off brief

Two alpha-globin attempts were examined: the original `/home/neil/godsgate_results/alpha-globin-bioinfo` bundle and the corrected Hermes-bridge-aware `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge` bundle. The first stock attempt was not a valid end-to-end stock result because Hermes was unavailable and the eventual scientific output came from a component-level fallback, while the corrected stock run had Hermes available but timed out after starting `homology_search`. The most likely mechanism for the corrected timeout is that stock protein homology planned remote BLAST against non-publication-ready seed `nr`/`nt` databases, with Godsgate's internal remote BLAST timeout longer than the external 600 second wrapper timeout.

## Scope

Inputs reviewed:

- Original archive: `/home/neil/godsgate_results/alpha-globin-bioinfo`
- Corrected archive: `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge`
- Stock workflow config: `configs/hermes_workflow.yaml`
- Homology/BLAST implementation: `bioagent/pipeline/homology.py`, `bioagent/integrations/blast.py`, `bioagent/config.py`

This report is based on files present in those bundles. It does not assume access to unarchived terminal state or a process supervisor log.

## Evidence inventory

| Evidence file | Role |
| --- | --- |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/report.md` | Human-readable first-run summary and fallback limitations. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt` | First-run environment/doctor snapshot, including Hermes failure and seed BLAST DB state. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_run.log` | First stock-run log; 0 bytes. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py` | Fallback script showing deliberate component-level overrides. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json` | Machine-readable fallback results and limitations. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.log` | Fallback summary: `CAN_RUN_PARTIALLY`, 5 non-self hits, 3 domains, 30.73 mean identity. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/makeblastdb.stdout.txt` | Proof the fallback built a 5-sequence custom BLAST database. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json` | Corrected doctor snapshot with Hermes healthy and Galaxy/BLAST diagnostics. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/stock_run_with_bridge.log` | Corrected stock-run log; 0 bytes. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json` | Corrected stock run state through preprocessing only. |
| `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl` | Corrected event timeline; last event is `homology_search_started`. |

## Timeline

### Attempt 1: original bundle

1. The chosen biological question targeted human hemoglobin subunit alpha and seed accession `NP_000508.1` (`/home/neil/godsgate_results/alpha-globin-bioinfo/question.txt:1`).
2. The first bundle says the run status was only `CAN_RUN_PARTIALLY` (`/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:3`).
3. The first bundle says the stock CLI run timed out after 600 seconds with an empty log, and that the report was produced from component-level execution (`/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:5`).
4. The first doctor snapshot shows Hermes inference failed because `http://127.0.0.1:8000` did not respond (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:150` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:153`).
5. The first fallback script explicitly disabled Hermes (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:93` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:98`).
6. The fallback script also disabled remote BLAST and changed the BLAST database root/name to a custom local `globin_panel` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:93` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:99`).
7. The fallback constructed a five-accession human globin panel, not full `nr`/`nt` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:103` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:110`).
8. `makeblastdb` added 5 sequences to that custom database (`/home/neil/godsgate_results/alpha-globin-bioinfo/makeblastdb.stdout.txt:3` through `/home/neil/godsgate_results/alpha-globin-bioinfo/makeblastdb.stdout.txt:10`).
9. The fallback ran local BLASTP, domain annotation, MAFFT, and heuristic inference through component calls (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:142` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:194`).
10. The fallback's own limitations state it was not a full `nr`/`nt` search, Hermes was disabled, and its BLAST evidence was not publication-strength (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:227` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:231`).

### Attempt 2: corrected Hermes bridge-aware stock run

1. The corrected doctor snapshot shows Hermes inference was `ok` and responded through `http://127.0.0.1:8000/health` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:150` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:153`).
2. The corrected stock run command in state was `bioagent.cli.py run NP_000508.1 --config configs/system.toml --agent hermes --workflow configs/hermes_workflow.yaml --json` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:50` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:59`).
3. The corrected run completed `parse_input`, `resolve_sequence`, and `preprocess` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:1` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:6`).
4. The corrected run's last event was `homology_search_started` with no corresponding completion event in the archived events file (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:7`).
5. The corrected state resolved the target as `NP_000508.1`, protein, `hemoglobin subunit alpha` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:259` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:266`).
6. The corrected state has no final report path (`report_path: null`) and no recorded errors (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:325` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:326`).

## What went wrong

### 1. The first stock run was not a valid stock end-to-end result

Confirmed. The first report states `CAN_RUN_PARTIALLY` and says the stock workflow timed out with an empty log while the report came from component-level execution (`/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:3` through `/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:5`). The first stock log is 0 bytes, confirmed by `wc -c`.

Impact: the first output cannot be treated as a completed Godsgate stock pipeline artifact.

### 2. Hermes was unavailable during the first attempt

Confirmed. The first doctor snapshot reports `hermes_inference` as `failed` and says the service did not respond at `http://127.0.0.1:8000` (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:150` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:153`).

Impact: any inference from that first fallback was not Hermes-backed.

### 3. The first fallback deliberately disabled Hermes

Confirmed. The fallback script sets `settings.hermes.enabled = False` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:93` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:98`). The component result records `source: heuristic` for function inference (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:264` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:285`).

Impact: the fallback proves local component execution, but it does not prove the Hermes inference bridge participated in the scientific result.

### 4. The first fallback deliberately avoided the stock homology path

Confirmed. The script changed `blast.database_root` to the archive's `blastdb`, set `blast.nr_database` to `globin_panel`, disabled remote fallback, and set `remote_mode` to `never` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:93` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:99`). The machine-readable result repeats those overrides (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:11` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:14`).

Impact: it was not the same path as the stock workflow that later timed out in homology search.

### 5. The first fallback used a five-sequence custom panel, not full discovery

Confirmed. The script lists five panel queries (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:103` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:110`), and `makeblastdb` added five sequences (`/home/neil/godsgate_results/alpha-globin-bioinfo/makeblastdb.stdout.txt:3` through `/home/neil/godsgate_results/alpha-globin-bioinfo/makeblastdb.stdout.txt:10`). The report explicitly says the database was a custom local panel and there were 5 non-self hits (`/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:15` through `/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:16`).

Impact: the fallback result is not exhaustive, not publication-grade homology discovery, and not equivalent to `nr`/`nt` search.

### 6. The fallback's own confidence number is context-limited

Confirmed. The component result reports function hypothesis confidence `1.0` and `source: heuristic` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:264` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:285`). The same result warns that the fallback used a small globin panel, not full `nr`/`nt`, and heuristic inference (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:297` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:300`).

Impact: the numerical confidence should not be read as publication-grade confidence.

### 7. The fallback produced biologically useful but non-final evidence

Confirmed. It found custom-panel BLASTP evidence, Globin domain hits, MAFFT alignment, and heuristic inference (`/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:15` through `/home/neil/godsgate_results/alpha-globin-bioinfo/report.md:40`). It also included a DUF8423 domain in the domain evidence (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:217` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_results.json:237`).

Impact: the fallback is useful as a component smoke/functional demonstration, but the domain and homology evidence need conservative interpretation.

### 8. The corrected stock run fixed Hermes but still did not finish

Confirmed. The corrected doctor shows Hermes `ok` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:150` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:153`), but the corrected events file ends at `homology_search_started` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:7`).

Impact: the original Hermes blocker was real but was not the only blocker.

### 9. The corrected stock run produced no homology, domain, inference, or report artifacts

Confirmed. The corrected archive and original output directory contain only `state.json` and `events.jsonl` for the run. The corrected `state.json` has `report_path: null` and no recorded errors (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:325` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:326`).

Impact: there are no stock Godsgate bioinformatics results to evaluate after preprocessing.

### 10. The corrected stock run log is empty

Confirmed. `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/stock_run_with_bridge.log` is 0 bytes.

Impact: the archive does not contain the subprocess traceback, exit code, timeout message, or stdout/stderr context. The timeout is supported by the wrapper account and by the missing completion event, not by a captured stock-run log.

### 11. The stock local BLAST databases were smoke-test seed databases

Confirmed. The first doctor reports `nt` as a smoke-test seed with 1 sequence and 39 bases (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:61` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:79`) and `nr` as a smoke-test seed with 1 sequence and 11 residues (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:83` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:101`). The corrected doctor shows the same seed state (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:61` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:95`).

Impact: local stock `nr`/`nt` were not publication-ready and were not suitable for exhaustive homology discovery.

### 12. Remote BLAST fallback was available and likely selected

Confirmed basis: both doctor snapshots say remote BLAST fallback was available (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:105` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:111`; `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:105` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:108`). The BLAST controller selects remote in fallback mode when the local database is not publication-ready (`bioagent/integrations/blast.py:176` through `bioagent/integrations/blast.py:182`).

Deduced: for the corrected stock protein input, the homology step likely launched remote BLAST instead of using the tiny local seed DBs.

Impact: remote BLAST introduced long-running network-bound behavior into a foreground command with a shorter external timeout.

### 13. The corrected stock protein run planned two homology searches

Confirmed. The workflow config maps protein homology to `blastp` and `tblastn` (`configs/hermes_workflow.yaml:45` through `configs/hermes_workflow.yaml:52`). The homology engine's protein plan returns `blastp` against `nr` and `tblastn` against `nt` (`bioagent/pipeline/homology.py:84` through `bioagent/pipeline/homology.py:89`).

Impact: the corrected stock run did more than the fallback's single local BLASTP check.

### 14. Parallel homology plus external timeout made the corrected stock run fragile

Confirmed basis: homology search runs multiple plan items through a `ThreadPoolExecutor` when `parallel_variants` is true and the plan has more than one item (`bioagent/pipeline/homology.py:35` through `bioagent/pipeline/homology.py:47`). The default config has `parallel_variants = True` and `remote_timeout_seconds = 900` (`bioagent/config.py:168` through `bioagent/config.py:173`). BLAST subprocesses use `remote_timeout_seconds` only for remote runs (`bioagent/integrations/blast.py:76` through `bioagent/integrations/blast.py:82`).

Deduced: the external 600 second wrapper could kill the stock run before Godsgate's own 900 second remote BLAST timeout fired and before the workflow persisted a structured homology error.

Impact: the system failed opaquely rather than producing a proper timeout artifact.

### 15. The first stock command and the fallback/corrected accession were not identical

Confirmed. The fallback question targets RefSeq `NP_000508.1` (`/home/neil/godsgate_results/alpha-globin-bioinfo/question.txt:1`), while the component script records the first stock run attempt command as `run P69905` (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:233` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.py:236`). The corrected stock run used `NP_000508.1` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:2` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/state.json:3`).

Impact: the first and corrected stock attempts are not perfectly identical reproductions.

### 16. Galaxy was reachable but not configured to rescue pipeline execution

Confirmed. The corrected doctor says Galaxy was reachable but had 0 account-visible workflows (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:164` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:197`). It also warns that no trusted Galaxy workflow is configured for `base` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:302` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:305`).

Impact: Galaxy was not a usable fallback for this stock sequence homology problem, and the broader Galaxy workflow trust issue remained.

### 17. Optional connector health had a warning

Confirmed. Both doctor snapshots show eggNOG connector health warning due TLS/SNI (`/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:617` through `/home/neil/godsgate_results/alpha-globin-bioinfo/doctor.txt:622`; `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:617` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:621`).

Impact: probably not causal for the sequence stock timeout, but still an environment warning.

### 18. Missing evidence prevents a fully deterministic root-cause claim

Confirmed gaps:

- First stock log is 0 bytes.
- Corrected stock log is 0 bytes.
- No process exit-code file was archived.
- No wrapper command transcript was archived.
- No BLAST command line/output file was persisted from the corrected stock run.
- Corrected `state.json` records no error even though the wrapper reported timeout.

Impact: the exact low-level subprocess state at timeout is not recoverable from the archive. The remote-BLAST timeout explanation is a high-probability deduction, not a directly logged exception.

## What did not go wrong

- Hermes bridge was fixed for the corrected run: the corrected doctor reports `hermes_inference` as `ok` (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:150` through `/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/doctor_port8000.json:153`).
- Sequence retrieval worked in the corrected stock run: `resolve_sequence_completed` records `NP_000508.1` from NCBI as a protein (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:4`).
- Preprocessing worked in the corrected stock run: `preprocess_completed` records length 142 (`/home/neil/godsgate_results/alpha-globin-bioinfo/stock_with_bridge/np-000508-1-20260614T035622Z/events.jsonl:6`).
- Local bioinformatics components can run in a constrained setup: the fallback completed local BLASTP, hmmscan/Pfam, MAFFT, and heuristic inference (`/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.log:1` through `/home/neil/godsgate_results/alpha-globin-bioinfo/component_run.log:7`).

## Final conclusion

Confidence: Medium-high.

Confirmed: both stock attempts failed to complete, both stock logs are empty, the original attempt had Hermes unavailable, the fallback was component-level and intentionally non-stock, and the corrected stock run stopped after `homology_search_started`. Deduced: the corrected stock run most likely spent the external 600 second timeout inside remote BLAST homology search, because stock protein homology plans `blastp` plus `tblastn`, local `nr`/`nt` are seed-only/non-publication-ready, remote fallback is enabled, and the internal remote BLAST timeout is 900 seconds. The remaining uncertainty is caused by missing stock stdout/stderr, missing exit-code capture, and absence of persisted BLAST command/provenance artifacts for the interrupted homology step.

## Highest-value follow-up

Add explicit homology timeout diagnostics to the low-level sequence workflow:

- Persist the exact BLAST command/provenance before launching each subprocess.
- Add a wrapper-visible timeout/status artifact when the process is externally terminated.
- Align external command timeout with `remote_timeout_seconds`, or set stock sequence runs to fail fast with a structured `REMOTE_BLAST_PENDING_OR_TIMEOUT` state.
- For reproducible offline checks, provide a supported local curated database mode instead of relying on remote BLAST when local `nr`/`nt` are seed-only.
