# Continue This Hermes Conversation

```bash
hermes --resume 20260712_003719_b45b4c
```

# Research Skills and Subagents That Could Strengthen Godsgate

Research performed on July 12, 2026.

## Truth Preflight

### Verified

- The live Hermes Skills Hub, GitHub API, project READMEs, licenses, and repository trees were inspected.
- Godsgate's current agent prompt and tool registry were inspected.
- Repository activity and star counts were checked on July 12, 2026. These counts will change over time.

### Not Yet Verified

- None of the candidates below has been installed or executed inside Godsgate as part of this research.
- Repository popularity does not establish scientific correctness. Every imported workflow still needs fixture tests, provenance checks, dependency checks, and scientific validation.

### Key Compatibility Finding

Godsgate does not currently load external `SKILL.md` files or dynamically spawn specialized research subagents. It currently exposes a fixed tool registry and workflow executor.

The easiest immediate route is therefore to give these skills to the Hermes agent controlling Godsgate. Direct Godsgate integration would require one of the following:

- a Godsgate skill adapter
- an MCP client
- an explicit subagent orchestration layer
- selected procedures translated into Godsgate-native tools and workflows

## Best Findings

## 1. Official Hermes Bioinformatics Gateway

This is the best immediate addition.

Hermes already publishes an official gateway to bioSkills and ClawBio:

- Identifier: `official/research/bioinformatics`
- Description: Gateway to 400+ bioinformatics skills from bioSkills and ClawBio
- Documentation: https://hermes-agent.nousresearch.com/docs/user-guide/skills/optional/research/research-bioinformatics

### Why It Fits

- It is an official Hermes integration and therefore the lowest-friction option.
- It lets the Hermes side select specialized methods before or during a Godsgate run.
- It avoids placing hundreds of skill documents directly into Godsgate's prompt.

### Preview and Installation

```bash
hermes skills inspect official/research/bioinformatics
hermes skills install official/research/bioinformatics
```

Recommendation: start here.

## 2. K-Dense Scientific Agent Skills

Repository: https://github.com/K-Dense-AI/scientific-agent-skills

This is the best broad scientific research library found.

### Verified Repository Facts

- MIT license
- Approximately 30,715 GitHub stars when checked
- 151 skill documents found in the repository tree
- Recently maintained
- Uses the open Agent Skills format

### Especially Useful Skills for Godsgate

- `literature-review`
  - multi-database systematic reviews
  - citation verification
  - reproducible search records
- `database-lookup`
  - documented public databases
  - explicit endpoints, pagination, filters, and provenance
- `bulk-rnaseq`
  - FASTQ through QC, alignment, quantification, differential expression, enrichment, and figures
- `citation-management`
- `scientific-writing`
- `research-lookup`
- `query-expansion`
- `biopython`
- `bioservices`
- `cellxgene-census`
- `depmap`
- `anndata`
- `arboreto`

### Strongest Value for Godsgate

- Better literature retrieval than Godsgate's current seed-style `search_literature` behavior.
- Better database query contracts.
- Concrete computational recipes for analyses Godsgate presently routes incompletely.

### Cautions

- Some K-Dense skills assume `parallel-cli`, OpenRouter, or other external services.
- Their instructions should be adapted to Godsgate's evidence contract rather than imported blindly.
- Some presentation requirements in the literature-review skill are not appropriate for every Godsgate output.

## 3. ClawBio

Repository: https://github.com/ClawBio/ClawBio

This is the best executable bioinformatics skill library found.

### Verified Repository Facts

- MIT license
- Approximately 1,037 GitHub stars when checked
- 99 `SKILL.md` files found in the repository tree
- The README reports 94 skills, 29 production-ready skills, 3,762 tests, and access to approximately 8,000 Galaxy tools
- Python 3.11+
- Local-first orientation

### High-Value Components

#### `bio-orchestrator`

- Detects VCF, FASTQ, BAM, CSV, PDB, and h5ad inputs.
- Routes requests to specialized workflows.
- Produces reports and reproducibility bundles.

#### `article-data-fetcher`

- Resolves DOI or PMID records to deposited datasets.
- Searches GEO, ENA, Zenodo, Figshare, Dryad, and OSF.
- Produces checksums and a download manifest.

#### `bioqc-mcp`

- Executes FastQC and MultiQC through CLI or MCP.

#### `de-summary`

- Interprets real DESeq2, edgeR, or limma output.

#### Other Relevant Skills

- `scrna-orchestrator`
- `rnaseq-de`
- `busco-assessor`
- `clinical-variant-reporter`
- `crispr-screen-triage`
- `data-extractor`

### Strongest Value for Godsgate

- `article-data-fetcher` could close a major gap between literature discovery and obtaining the associated research data.
- Its reproducibility bundles align closely with Godsgate's provenance goals.
- Its QC and RNA-seq skills could supplement Godsgate's incomplete Galaxy pathways.

### Cautions

- Only a subset is described as production-ready.
- Individual skills have different dependencies, API requirements, and maturity levels.
- Clinical and personal-genomics skills should not be exposed by default.

## 4. GPTomics bioSkills

Repository: https://github.com/GPTomics/bioSkills

This is the best detailed procedural reference library found.

### Verified Repository Facts

- MIT license
- Approximately 1,007 GitHub stars when checked
- 562 `SKILL.md` files found in the repository tree
- Supports the open Agent Skills ecosystem
- Includes benchmark documentation

### Coverage

- BAM and SAM processing
- FASTA and sequence operations
- BLAST and alignment
- ATAC-seq
- RNA-seq
- single-cell analysis
- variant calling
- population genetics
- alternative splicing
- methylation
- pathway analysis
- phylogenetics
- structural variation

### Strongest Value

Use it as a methods reference library from which Godsgate selects narrowly relevant skills. It provides considerably deeper procedural coverage than Godsgate's current general-purpose prompt.

### Cautions

- Installing all 562 skills would create routing and context noise.
- Many workflows require substantial R/Bioconductor, Conda, and native-tool environments.
- Prefer selective retrieval based on the requested analysis type.

## 5. Arc Institute SRAgent

Repository: https://github.com/ArcInstitute/SRAgent

This is the best targeted specialist agent found for sequencing archive work.

### Verified Repository Facts

- MIT license
- Approximately 176 GitHub stars when checked
- Includes an installable `sragent` skill
- Designed specifically for SRA, GEO, Entrez, publications, and sequencing metadata

### Capabilities

- GSE, SRX, SRR, ERP, and PRJ accession conversion
- Entrez search, fetch, summary, and link operations
- SRA BigQuery
- SRA metadata inspection
- manuscript discovery and downloading
- scRNA-seq technology identification
- dataset-to-publication linkage

### Strongest Value for Godsgate

- It can serve as a dedicated dataset-acquisition specialist.
- It is a better fit than asking the general Godsgate research workflow to resolve all SRA and GEO relationships itself.
- It could feed resolved accessions and files into Godsgate's existing data-acquisition and Galaxy-staging layers.

### Cautions

- Some functionality requires cloud credentials, API keys, or an external model.
- Integrate deterministic retrieval components first instead of adopting the entire agent runtime immediately.

## 6. PubMed MCP Server

Repository: https://github.com/cyanheads/pubmed-mcp-server

This is the best literature tool backend found.

### Verified Repository Facts

- Apache-2.0 license
- Approximately 121 GitHub stars when checked
- PubMed and Europe PMC search
- Full-text retrieval through PMC, Europe PMC, and Unpaywall
- Citation and MeSH operations
- Supports stdio and streamable HTTP MCP

### Strongest Value

- Replace or supplement Godsgate's broad literature seed generation with real structured retrieval.
- Provide the primary tool surface for a literature-specialist subagent.
- Use MCP as a cleaner integration boundary than copying another project's internal agent framework.

### Related Alternative

`u9401066/pubmed-search-mcp` reports approximately 40 tools and multiple literature sources:

https://github.com/u9401066/pubmed-search-mcp

It is broader, but the cyanheads server appeared more established when checked.

## 7. Targeted Biomedical MCP Servers

Promising targeted repositories include:

- PDBe MCP: https://github.com/PDBeurope/PDBe-MCP-Servers
- BioThings MCP: https://github.com/longevity-genie/biothings-mcp
- gget MCP: https://github.com/longevity-genie/gget-mcp
- Open Targets MCP: https://github.com/nickzren/opentargets-mcp
- ENCODE toolkit: https://github.com/ammawla/encode-toolkit
- AlphaFold MCP: https://github.com/Augmented-Nature/AlphaFold-MCP-Server
- BioContextAI biomedical MCP registry: https://github.com/biocontext-ai/registry
- Bioinformatics workflow knowledge-graph MCP: https://github.com/variomeanalytics/bioinformatics-agent-skills

These should be treated as tool backends, not independent scientific authorities. Godsgate should preserve source identifiers, API responses, database versions, retrieval timestamps, and any transformations applied to returned records.

## 8. Multi-Agent Architectures Worth Borrowing

### BioAgents

Repository: https://github.com/bio-xyz/BioAgents

Its role decomposition is useful:

1. Planning agent
2. Literature agent
3. Analysis agent
4. Hypothesis agent
5. Reflection agent
6. Reply agent
7. File-upload agent

However, its README explicitly says the repository is archived and no longer maintained. Godsgate should borrow the architecture rather than depend on this implementation.

### Other Candidates

- GenoMAS: https://github.com/Liu-Hy/GenoMAS
  - Multi-agent gene-expression workflows
- NVIDIA biomedical research agent: https://github.com/NVIDIA-AI-Blueprints/biomedical-aiq-research-agent
  - Apache-2.0
  - Potentially useful as Godsgate's BioNeMo integrations expand
- STELLA: https://github.com/zaixizhang/STELLA
  - Self-evolving biomedical research agent
- CASSIA: https://github.com/ElliotXie/CASSIA
  - Specialized multi-agent single-cell annotation
- SRAgent
  - The best narrow, production-oriented specialist among the inspected agent projects

## Candidates Not Recommended as First Priorities

### `bio-xyz/BioAgents`

Use its architecture only because the repository is archived.

### `jaechang-hits/SciAgent-Skills`

This is a large and promising collection, but GitHub reported `NOASSERTION` for its license. Resolve licensing before copying or adapting its materials.

Repository: https://github.com/jaechang-hits/SciAgent-Skills

### `aipoch/medical-research-skills`

This repository is very large, with approximately 605 skills and 1,403 GitHub stars when checked, but it is heavily medical and clinical. Importing it broadly would create substantial overlap and routing noise.

Repository: https://github.com/aipoch/medical-research-skills

### Generic Research-Agent Skills

Generic research skills from skills.sh or ClawHub are usually less valuable for Godsgate than the biology-specific libraries above.

## Recommended Godsgate Subagent Design

Rather than creating a swarm of loosely defined agents, use six bounded roles with explicit permissions and machine-readable output contracts.

## 1. Research Planner

Responsibilities:

- Convert the user's question into retrieval and analysis contracts.
- Select relevant skills, databases, and execution routes.
- Identify missing scientific constraints.

Restriction:

- Cannot write final scientific conclusions.

## 2. Literature Librarian

Responsibilities:

- Use PubMed/Europe PMC MCP and K-Dense literature-review methods.
- Return resolved papers, stable identifiers, abstracts or full text, query provenance, and retrieval timestamps.

Restriction:

- Cannot invent or extrapolate claims beyond the retrieved sources.

## 3. Dataset Resolver

Responsibilities:

- Use SRAgent and ClawBio `article-data-fetcher`.
- Resolve papers to GEO, SRA, ENA, Zenodo, and other repository records.
- Validate checksums, formats, organism identity, reference builds, and sample metadata.

Restriction:

- Cannot treat a search result, placeholder, or accession candidate as a downloaded and validated dataset.

## 4. Bioinformatics Analyst

Responsibilities:

- Use selected bioSkills, ClawBio components, local binaries, and Galaxy.
- Execute the requested analysis.
- Return commands, parameters, logs, outputs, and environment details.

Restriction:

- Cannot describe an unexecuted workflow as a result.

## 5. Evidence and Statistics Critic

Responsibilities:

- Check design, replication, controls, statistical assumptions, multiple-testing correction, source quality, and claim strength.
- Attempt to falsify proposed conclusions.
- Produce blockers, confidence downgrades, and required follow-up checks.

Restriction:

- Cannot silently repair or reinterpret results. It must identify the evidence causing every downgrade.

## 6. Synthesis Editor

Responsibilities:

- Write only from accepted evidence rows.
- Separate observed, predicted, inferred, and speculative claims.
- Maintain claim-to-evidence traceability.

Restriction:

- Cannot add sources, identifiers, numerical results, or methods that were not supplied by the upstream agents and accepted by the evidence gate.

This role separation fits Godsgate's evidence contract better than a loosely conversational multi-agent architecture.

## Recommended Implementation Order

## Phase 1: Immediate, Low Risk

1. Install the official Hermes `bioinformatics` gateway.
2. Add and test PubMed MCP.
3. Use the new skills through the Hermes controller around Godsgate.
4. Pilot only a small curated set:
   - literature review
   - database lookup
   - ClawBio article-data-fetcher
   - SRAgent
   - ClawBio bio-orchestrator

## Phase 2: Godsgate-Native Skill Adapter

1. Add a `SkillSpec` registry parallel to `ToolSpec`.
2. Load only approved skills from a pinned allowlist.
3. Record source repository, source revision, license, dependency state, and checksum.
4. Route skills according to input type, requested analysis, and available dependencies.
5. Require an execution receipt before a skill can support a result claim.
6. Distinguish instructions, executable tools, retrieved evidence, and generated output in the artifact schema.

## Phase 3: Bounded Subagents

1. Add planner, librarian, dataset-resolver, analyst, critic, and editor roles.
2. Give every role a strict JSON output contract.
3. Permit the editor to consume only accepted evidence records.
4. Add adversarial fixtures where one subagent returns plausible but unsupported material.
5. Verify that the critic or evidence gate rejects unsupported material.
6. Preserve all prompts, tool calls, tool results, model versions, and handoff records as provenance.

## Prioritized Shortlist

| Priority | Candidate | Primary Contribution |
|---:|---|---|
| 1 | Official Hermes bioinformatics gateway | Immediate access to bioSkills and ClawBio |
| 2 | PubMed MCP Server | Resolved literature and full-text retrieval |
| 3 | ClawBio article-data-fetcher | Paper-to-dataset acquisition |
| 4 | Arc Institute SRAgent | SRA/GEO metadata and accession specialist |
| 5 | K-Dense database-lookup | Reproducible structured database querying |
| 6 | K-Dense literature-review | Systematic evidence synthesis |
| 7 | ClawBio bio-orchestrator | Input-aware analysis routing |
| 8 | Selected GPTomics bioSkills | Deep workflow-specific procedures |
| 9 | ClawBio QC and RNA-seq skills | Executable QC and expression analysis |
| 10 | BioAgents role architecture | Planning, analysis, hypothesis, and reflection pattern only |

## Bottom Line

The strongest combination is not another monolithic research agent. It is:

- the official Hermes bioinformatics gateway for skill discovery
- PubMed MCP for literature retrieval
- SRAgent and ClawBio article-data-fetcher for dataset resolution
- selectively loaded GPTomics, K-Dense, and ClawBio methods for analysis
- a Godsgate-native critic that enforces the existing evidence contract

This combination would materially improve Godsgate's weak points, especially resolved literature retrieval, paper-to-data linkage, workflow selection, and specialized analyses, without weakening its anti-bluffing design.

## Research and Project-Policy Notes

- No candidate was installed during the discovery pass.
- No Godsgate source files were modified during the discovery pass.
- No research subagents were spawned during the discovery pass.
- `conductor report --last` was attempted, but it could not produce a report because `/home/neil/.codex/conductor/state/conductor.db` did not exist.
