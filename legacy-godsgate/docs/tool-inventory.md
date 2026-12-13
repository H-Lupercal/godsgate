# Godsgate Tool Inventory

Last updated: 2026-06-30.

This is a planning index of tools, APIs, databases, and Galaxy capabilities that
Godsgate already uses, has recently specified, or should consider next. It
consolidates `TODO.md`, `docs/external-tool-sources.md`, the V1 specs, the Galaxy
registries, and the comparative-genomics / annotation additions identified during
roadmap review.

Statuses are intentionally conservative:

- **Implemented**: Godsgate has a local/API integration, controller method, registry
  surface, or configured Galaxy template in this working tree.
- **Candidate**: good fit for Godsgate's local-runner / Galaxy-template pattern,
  but not implemented as a Godsgate executor yet.
- **Gated**: plausible, but blocked by GPU, model weights, license, credentials,
  safety review, or terms.
- **Read-only**: evidence/source connector, not an executor.
- **Deprecated / avoid**: useful historical context, but not a good next add.

Every external fact here is perishable. Before writing or executing a spec, copy
fresh source evidence into `docs/external-tool-sources.md` or a machine-readable
successor and keep failures fail-closed.

## Implemented Local And API Runners

| Tool | What It Adds | Godsgate Status | Link |
|---|---|---|---|
| BLAST+ | Sequence similarity search against local or remote nucleotide/protein databases. | Implemented local/remote runner; publication-grade vs seed DBs are gate-checked. | <https://blast.ncbi.nlm.nih.gov/doc/blast-help/downloadblastdata.html> |
| DIAMOND | Fast protein similarity search, especially SwissProt-style protein evidence. | Implemented local runner/backend. | <https://github.com/bbuchfink/diamond> |
| MAFFT | Multiple-sequence alignment. | Implemented alignment runner. | <https://mafft.cbrc.jp/alignment/software/> |
| Clustal Omega | Multiple-sequence alignment fallback/alternative. | Implemented alignment runner. | <http://www.clustal.org/omega/> |
| HMMER `hmmscan` | Pfam/domain annotation. | Implemented through domain annotation/Pfam support. | <http://hmmer.org/> |
| IQ-TREE 3 | Maximum-likelihood phylogenetic tree inference. | Implemented local runner and claim gate. | <https://github.com/iqtree/iqtree3> |
| HMMER `hmmbuild` / `hmmsearch` | Build and search custom profile HMMs. | Implemented local runner and claim gate. | <http://hmmer.org/> |
| GeneRax | Gene-tree/species-tree reconciliation against a supplied species tree. | Implemented local runner; species tree required. | <https://github.com/BenoitMorel/GeneRax> |
| AlphaFold DB API | Fetch precomputed AlphaFold structures by UniProt accession; no GPU. | Implemented read-only API client/tool. | <https://alphafold.ebi.ac.uk/api-docs> |
| AlphaMissense | Indexed lookup of precomputed human missense predictions; no GPU or API key. | Implemented local dataset client/tool with versioned index validation; prediction-only and non-clinical. | <https://github.com/google-deepmind/alphamissense> |
| ESM Atlas | Fetch precomputed ESMFold structures for MGnify protein identifiers; no API key. | Implemented best-effort, schema-strict public API lookup; disabled by default and never load-bearing. | <https://esmatlas.com/about> |
| Foldseek | Structure similarity search, local or remote. | Implemented local/remote runner and structural-homology gate. | <https://github.com/steineggerlab/foldseek> |
| Biohub ESM C / ESMFold2 | Hosted residue embeddings and single-sequence structure prediction. | Implemented direct HTTPS adapter; API token required; no local model runtime. | <https://biohub.ai> |
| NVIDIA Boltz-2 / OpenFold3 NIM | Hosted complex/affinity and structure prediction. | Implemented operation-specific synchronous REST contracts; NVIDIA key required. | <https://docs.nvidia.com/nim/bionemo/> |
| DeepTMHMM / SignalP 6 | Topology and signal-peptide prediction through BioLib. | Implemented fixed-operation isolated worker; token and accepted DTU/BioLib terms required. | <https://biolib.com/docs/using-applications/python/> |
| ESMFold v1 / ColabFold | Optional local single-sequence structure prediction. | Implemented gated runners; local weights/SDK or binary and GPU posture required. | <https://github.com/facebookresearch/esm> |
| Boltz-2 / Chai-1 local | Optional local complex prediction; Boltz also exposes native affinity fields. | Implemented gated, ranked-output runners. Chai affinity requests fail closed. | <https://github.com/jwohlwend/boltz> |
| AlphaFold 3 local | Optional all-atom complex prediction using official input v4. | Implemented gated runner; weights terms, non-commercial acknowledgement, databases, and GPU required. | <https://github.com/google-deepmind/alphafold3> |
| DeepFRI | Local GO/EC probability prediction from sequence. | Implemented gated runner with strict ontology and score validation. | <https://github.com/flatironinstitute/DeepFRI> |

## Implemented Literature, Citation, And Evidence APIs

| Tool / Source | What It Adds | Godsgate Status | Link |
|---|---|---|---|
| Crossref REST API | DOI metadata and citation verification. | Implemented connector/hardening path; citation verification uses fail-closed semantics. | <https://www.crossref.org/documentation/retrieve-metadata/rest-api/> |
| OpenAlex API | Literature discovery and metadata. | Implemented connector; API-key support added, key requirement is perishable. | <https://developers.openalex.org/> |
| Europe PMC REST API | Literature search and biomedical publication metadata. | Implemented connector. | <https://europepmc.org/RestfulWebService> |
| NCBI E-utilities / Entrez | PubMed, gene, nucleotide, protein, and sequence retrieval. | Implemented connector; optional API key. | <https://www.ncbi.nlm.nih.gov/books/NBK25497/> |
| bioRxiv API | Preprint discovery. | Implemented connector; endpoint shape should be rechecked before spec work. | <https://api.biorxiv.org/> |
| medRxiv API | Medical preprint discovery. | Implemented connector; endpoint shape should be rechecked before spec work. | <https://api.biorxiv.org/> |

## Implemented Read-Only Database Connectors

| Tool / Source | What It Adds | Godsgate Status | Link |
|---|---|---|---|
| UniProt | Protein sequence and annotation evidence. | Implemented connector. | <https://www.uniprot.org/> |
| Ensembl | Gene/transcript/protein lookup. | Implemented connector. | <https://rest.ensembl.org/> |
| Ensembl Genomes | Non-vertebrate genome evidence. | Implemented connector, experimental. | <https://rest.ensemblgenomes.org/> |
| RCSB PDB Data API | Experimental structure metadata, ligands, methods, citations. | Implemented connector; TODO asks for richer metadata. | <https://data.rcsb.org/> |
| CATH | Protein structural classification. | Implemented read-only connector. | <https://www.cathdb.info/> |
| SCOP | Protein structural classification. | Implemented read-only connector. | <https://scop.berkeley.edu/> |
| Superfamily | HMM/SCOP-derived domain family evidence. | Implemented read-only connector. | <https://supfam.org/> |
| Pfam | Protein families/domains. | Implemented connector and local HMM database support. | <https://www.ebi.ac.uk/interpro/entry/pfam/> |
| CDD | Conserved domains. | Implemented read-only connector. | <https://www.ncbi.nlm.nih.gov/Structure/cdd/cdd.shtml> |
| PROSITE | Protein domains, motifs, and families. | Implemented read-only connector. | <https://prosite.expasy.org/> |
| SMART | Domain architecture evidence. | Implemented read-only connector. | <http://smart.embl.de/> |
| TIGRFAMs | Protein family/domain HMM evidence. | Implemented read-only connector. | <https://www.ncbi.nlm.nih.gov/genome/annotation_prok/evidence/> |
| KEGG | Pathway and orthology evidence. | Implemented read-only connector. | <https://www.kegg.jp/> |
| Reactome | Curated pathway evidence. | Implemented read-only connector. | <https://reactome.org/> |
| PANTHER | Protein families, pathways, and GO mappings. | Implemented read-only connector. | <https://www.pantherdb.org/> |
| BioCyc | Pathway/genome database evidence. | Implemented read-only connector. | <https://biocyc.org/> |
| BRENDA | Enzyme evidence. | Implemented read-only connector. | <https://www.brenda-enzymes.org/> |
| CAZy | Carbohydrate-active enzyme families. | Implemented read-only connector. | <https://www.cazy.org/> |
| MEROPS | Peptidase families. | Implemented read-only connector. | <https://www.ebi.ac.uk/merops/> |
| eggNOG | Orthology/function evidence as a read-only source. | Implemented read-only connector; runner not implemented. | <https://eggnogdb.embl.de/> |
| OMA | Orthology evidence. | Implemented read-only connector. | <https://omabrowser.org/> |
| OrthoDB | Orthology evidence. | Implemented read-only connector. | <https://www.orthodb.org/> |
| STRING | Protein interaction evidence. | Implemented read-only connector. | <https://string-db.org/> |
| BioGRID | Interaction evidence. | Implemented read-only connector. | <https://thebiogrid.org/> |
| Rfam | ncRNA family evidence. | Implemented read-only connector; no local Infernal runner yet. | <https://rfam.org/> |
| miRBase | microRNA annotation. | Implemented read-only connector. | <https://www.mirbase.org/> |
| NONCODE | Noncoding RNA evidence. | Implemented read-only connector. | <http://www.noncode.org/> |
| GEO | Expression dataset discovery. | Implemented read-only connector. | <https://www.ncbi.nlm.nih.gov/geo/> |
| ArrayExpress / BioStudies | Expression dataset discovery. | Implemented read-only connector. | <https://www.ebi.ac.uk/biostudies/arrayexpress> |
| UCSC Genome Browser | Genome-browser evidence. | Implemented read-only connector. | <https://genome.ucsc.edu/> |
| ENA | Sequence archive evidence. | Implemented read-only connector. | <https://www.ebi.ac.uk/ena/browser/home> |
| DDBJ | Sequence archive evidence. | Implemented read-only connector. | <https://www.ddbj.nig.ac.jp/> |

## Implemented Or Cataloged Galaxy Capabilities

| Tool / Workflow | What It Adds | Godsgate Status | Link |
|---|---|---|---|
| usegalaxy.org | Public Galaxy execution target via BioBlend. | Implemented service integration; execution requires valid API key and account. | <https://usegalaxy.org> |
| Intergalactic Workflow Commission (IWC) | Reviewed Galaxy workflow source catalog. | Cataloged trusted source; not automatically runnable until imported/validated. | <https://iwc.galaxyproject.org/> |
| DESeq2 | Bulk RNA-seq differential expression from count matrix/sample sheet. | Galaxy tool registry entry is trusted/validated. | <https://bioconductor.org/packages/DESeq2/> |
| edgeR | Bulk RNA-seq differential expression. | Trusted-provenance Galaxy registry entry; no full smoke parity yet. | <https://bioconductor.org/packages/edgeR/> |
| limma-voom | Bulk RNA-seq differential expression and normalized counts. | Trusted-provenance Galaxy registry entry; no full smoke parity yet. | <https://bioconductor.org/packages/limma/> |
| Bakta | Bacterial/MAG/plasmid genome annotation. | Galaxy candidate template; local runner not implemented. | <https://github.com/oschwengers/bakta> |
| Prokka | Prokaryotic/viral genome annotation wrapper. | Galaxy candidate template; exact server tool id must be verified before promotion. | <https://training.galaxyproject.org/training-material/topics/genome-annotation/tutorials/annotation-with-prokka/tutorial.html> |
| BUSCO | Genome/transcriptome/protein-set completeness QC. | Galaxy candidate/source; local runner not implemented. | <https://busco.ezlab.org/> |
| Kraken2 | Metagenomic taxonomic classification. | Trusted Galaxy source; local runner not implemented. | <https://ccb.jhu.edu/software/kraken2/> |
| Bracken | Species abundance from Kraken reports. | Trusted Galaxy source; local runner not implemented. | <https://ccb.jhu.edu/software/bracken/> |
| Falco | FastQC-compatible read QC. | Trusted Galaxy source. | <https://github.com/smithlabcode/falco> |
| featureCounts | Assign aligned reads to genomic features; produce count tables. | Trusted Galaxy source. | <https://subread.sourceforge.net/> |
| MultiQC | Aggregate QC reports. | Trusted Galaxy source. | <https://multiqc.info/> |
| Scanpy Normalize | Single-cell AnnData normalization. | Trusted Galaxy source. | <https://scanpy.readthedocs.io/> |
| IWC BRAKER3 workflow | Biodiversity/eukaryotic genome annotation workflow. | Trusted workflow source; not auto-runnable until imported/validated. | <https://github.com/galaxyproject/iwc/tree/main/workflows/genome_annotation/annotation-braker3> |
| IWC fluorescence nuclei segmentation workflow | Imaging segmentation/counting workflow. | Trusted workflow source; not auto-runnable until imported/validated. | <https://github.com/galaxyproject/iwc/tree/main/workflows/imaging/fluorescence-nuclei-segmentation-and-counting> |
| IWC RNA-seq DE workflow | Two-condition RNA-seq workflow. | Trusted workflow source; not auto-runnable until imported/validated. | <https://github.com/galaxyproject/iwc/tree/main/workflows/transcriptomics/rnaseq-de> |
| IWC Scanpy clustering workflow | Single-cell preprocessing/clustering workflow. | Trusted workflow source; not auto-runnable until imported/validated. | <https://github.com/galaxyproject/iwc/tree/main/workflows/scRNAseq/scanpy-clustering> |

## Recommended Next Workhorse Pack: Annotation And Homology

These are the strongest next additions because they fit Godsgate's successful
pattern: local CLI, bioconda-friendly, mostly CPU, explicit databases, clear
artifacts, and fail-closed capability checks.

| Tool | What It Adds | Suggested Godsgate Role | Link |
|---|---|---|---|
| MMseqs2 | Ultra-fast sequence search, clustering, and MSA generation; scales beyond BLAST/DIAMOND. | Candidate local runner; useful backbone for clustering and remote-homology prep. | <https://github.com/soedinglab/MMseqs2> |
| HH-suite / HHblits / HHsearch | Profile-profile HMM search for twilight-zone homology and fold recognition. | Candidate local runner; strengthens remote homology claims. | <https://github.com/soedinglab/hh-suite> |
| eggNOG-mapper | Orthology-based functional annotation, GO/KEGG/COG/EC mapping. | Candidate local runner; mind AGPL-3 license posture. | <https://github.com/eggnogdb/eggnog-mapper> |

## Strong Second Wave: Comparative Genomics And RNA Annotation

| Tool | What It Adds | Suggested Godsgate Role | Link |
|---|---|---|---|
| OrthoFinder | Orthogroups, gene trees, species trees, duplication events. | Candidate local runner; pairs naturally with IQ-TREE/GeneRax. | <https://github.com/davidemms/OrthoFinder> |
| Infernal `cmscan` | Covariance-model search for ncRNA families, especially Rfam. | Candidate local runner; turns Rfam from read-only evidence into executed ncRNA annotation. | <http://eddylab.org/infernal/> |
| tRNAscan-SE | tRNA gene detection and classification. | Candidate local runner; complements Infernal/Rfam for ncRNA annotation. | <http://trna.ucsc.edu/tRNAscan-SE/> |

## Metagenomics, Genome Quality, And Strain Resolution

| Tool | What It Adds | Suggested Godsgate Role | Link |
|---|---|---|---|
| Kraken2 | Read-level taxonomic classification for metagenomics/microbiome work. | Candidate local runner; Galaxy source already cataloged. | <https://github.com/DerrickWood/kraken2> |
| Bracken | Abundance estimation from Kraken reports. | Candidate local runner; Galaxy source already cataloged. | <https://github.com/jenniferlu717/Bracken> |
| CheckM2 | Bacterial/archaeal/MAG completeness and contamination QC. | Candidate local runner; complements BUSCO. | <https://github.com/chklovski/CheckM2> |
| FastSpar | Fast SparCC-style correlation networks for compositional microbiome data. | Candidate local runner; preferred over original Python 2 SparCC. | <https://github.com/scwatts/fastspar> |
| inStrain | Metagenomic strain microdiversity and strain detection. | Candidate local runner. | <https://github.com/MrOlm/inStrain> |
| StrainPhlAn 4 | Marker-based strain tracking in metagenomes. | Candidate local runner. | <https://github.com/biobakery/MetaPhlAn> |

## Protein Feature, Localization, And Function Prediction

| Tool | What It Adds | Suggested Godsgate Role | Link |
|---|---|---|---|
| DeepTMHMM | Transmembrane topology prediction. | Implemented through the gated BioLib worker. | <https://biolib.com/DTU/DeepTMHMM/> |
| SignalP 6.0 | Signal peptide prediction. | Implemented through the gated BioLib worker. | <https://biolib.com/DTU/SignalP-6/> |
| DeepLoc 2.1 | Protein subcellular localization prediction. | Routed through the managed model gateway; blocked until the remote worker is deployed. | <https://services.healthtech.dtu.dk/services/DeepLoc-2.1/> |
| DeepCoil2 | Coiled-coil prediction. | Candidate with Python-version friction. | <https://github.com/labstructbioinf/DeepCoil2> |
| CLEAN | EC-number function prediction from learned representations. | Blocked: native outputs are lower-is-better cluster distances, while the current evidence schema assumes higher-is-better confidence. | <https://github.com/tttianhao/CLEAN> |
| DeepFRI | Protein function prediction for GO/EC terms using sequence/structure features. | Implemented gated local sequence runner. | <https://github.com/flatironinstitute/DeepFRI> |

## Read-Only Structure And Domain Roadmap

| Tool / Source | What It Adds | Godsgate Status | Link |
|---|---|---|---|
| AlphaFold DB | Predicted structures and pLDDT/PAE by UniProt accession. | Implemented as API client; still useful as a roadmap row for structure evidence. | <https://alphafold.ebi.ac.uk/api-docs> |
| RCSB PDB Data API | Experimental structure metadata, ligands, assemblies, citations. | Read-only connector exists; TODO calls for richer evidence capture. | <https://data.rcsb.org/> |
| InterPro API | Unified families/domains/GO across Pfam, PANTHER, CDD, Gene3D, SMART. | Candidate unified connector; member connectors already exist. | <https://www.ebi.ac.uk/interpro/api/> |
| ESM Atlas | Metagenomic predicted structures and fold/search context. | Implemented best-effort read-only lookup; provider failures remain blockers rather than not-found results. | <https://esmatlas.com/about> |

## Model-Backed Structure, Complex, And Hypothesis Tools

These require the shared evidence contract before their outputs can support claims.
Most also require GPU, API credentials, model weights, or terms review.

| Tool | What It Adds | Status / Gate | Link |
|---|---|---|---|
| ESMC / ESM3 | Embeddings, logits, sequence scoring, multimodal generative model evidence. | Gated candidate; requires token/local model setup and safety guardrails. | <https://github.com/evolutionaryscale/esm> |
| ESMFold2 | Fast single-sequence structure prediction. | Implemented hosted adapter; structure prediction remains optional, not default. | <https://github.com/Biohub/esm> |
| Structure comparison / hypothesis ranker | Cross-evidence ranking over BLAST, InterPro, RCSB, AlphaFold DB, Foldseek, ESM, citations. | Candidate Godsgate-owned layer, not a third-party tool. | n/a |
| Boltz-2 | Complex structure and binding-affinity prediction. | Implemented hosted and gated local runners. | <https://github.com/jwohlwend/boltz> |
| Chai-1 | AF3-like multimodal complex prediction. | Implemented gated local structure runner; no affinity substitution. | <https://github.com/chaidiscovery/chai-lab> |
| AlphaFold 3 | Biomolecular complex prediction. | Implemented gated local runner; weights/outputs remain under separate terms and require GPU/databases. | <https://github.com/google-deepmind/alphafold3> |
| Protenix | AF3-style open predictor. | Track-only until maturity/license are reverified. | <https://github.com/bytedance/Protenix> |
| ColabFold | AF2-style folding plus MMseqs2 MSA workflow. | Implemented gated local single-sequence runner; remote/local MSA modes remain unsupported until configured explicitly. | <https://github.com/sokrypton/ColabFold> |
| OpenFold | Trainable PyTorch AF2 reproduction/local fallback. | Track-only GPU candidate. | <https://github.com/aqlaboratory/openfold> |

## Design, Docking, Variant, Imaging, And External Skill Tracks

| Tool | What It Adds | Status / Gate | Link |
|---|---|---|---|
| RFdiffusion | De novo protein, motif scaffolding, binder design. | Gated design-mode candidate; requires safety review and explicit non-validation language. | <https://github.com/RosettaCommons/RFdiffusion> |
| ProteinMPNN | Sequence design/scoring for fixed/generated backbones. | Gated design-mode candidate. | <https://github.com/dauparas/ProteinMPNN> |
| DiffDock | Protein-ligand docking poses and confidence, not affinity. | Gated docking candidate; no therapeutic claims. | <https://github.com/gcorso/DiffDock> |
| AutoDock Vina | Docking and virtual-screening baseline. | Gated docking candidate; CPU-friendly. | <https://github.com/ccsb-scripps/AutoDock-Vina> |
| GNINA | Docking with CNN scoring. | Gated candidate; component licenses must be rechecked. | <https://github.com/gnina/gnina> |
| AlphaMissense | Precomputed human missense predictions. | Implemented local indexed lookup; explicitly non-clinical and human-only. | <https://github.com/google-deepmind/alphamissense> |
| GigaTIME | H&E pathology to virtual multiplex immunofluorescence. | Exploratory imaging/pathology branch; non-clinical, terms unverified. | <https://huggingface.co/prov-gigatime/GigaTIME> |
| NVIDIA Parabricks | GPU-accelerated germline/somatic/DeepVariant variant calling. | Exploratory GPU/Docker branch; EULA must be rechecked. | <https://docs.nvidia.com/clara/parabricks> |
| NVIDIA BioNeMo / NIM | Hosted/local biological foundation-model service layer. | Exploratory credentialed model-service branch. | <https://docs.nvidia.com/bionemo-framework/> |
| BioClaw-style external skills | Safely consume external bioinformatics skill modules. | Candidate Godsgate adapter; must sandbox, allowlist, and artifactize outputs. | n/a |

## Deprecated, Fragile, Or Avoid-First Tools

| Tool | Why Not First | Preferred Direction | Link |
|---|---|---|---|
| original SparCC | Python 2 era / effectively dead for this use. | Use FastSpar. | <https://github.com/scwatts/fastspar> |
| Latent Strain Analysis | Python 2 abandonware. | Use inStrain / StrainPhlAn. | n/a |
| original AnGST | Python 2 abandonware. | Use GeneRax for reconciliation. | <https://github.com/BenoitMorel/GeneRax> |
| dbOTU3 | Runs on Python 3 but semi-dormant and overlaps QIIME-style workflows. | Low priority after Kraken/Bracken/FastSpar. | <https://github.com/avoorhis/dbotu3> |
| ESM Atlas as a required or bulk backend | The shared API is rate limited and missing-ID behavior is not uniformly documented. | Use it only as a best-effort lookup; prefer AlphaFold DB plus Foldseek or a gated local predictor for required execution. | <https://esmatlas.com/about> |
| Local AlphaFold / ColabFold as default path | GPU/database/runtime heavy. | Use AFDB lookup first; keep local prediction optional. | <https://github.com/sokrypton/ColabFold> |

## Recommended Build Order From This Inventory

1. **Annotation & Homology power pack**: MMseqs2, HH-suite, eggNOG-mapper.
2. **Comparative genomics / ncRNA pack**: OrthoFinder, Infernal `cmscan`, tRNAscan-SE.
3. **Metagenomics quality pack**: Kraken2, Bracken, CheckM2, then FastSpar/inStrain/StrainPhlAn.
4. **Protein-feature gated pack**: DeepTMHMM, SignalP, DeepLoc, DeepCoil2.
5. **Model-backed tools**: CLEAN/DeepFRI and ESM-class tools only after the shared
   evidence contract is in place.

## Claude Science Tool Stack Snapshot (2026-06-30)

This is an external product snapshot from Anthropic/Claude pages, not a claim
that Godsgate implements these integrations. Treat it as a comparison surface
and reverify before turning any row into a Godsgate spec.

| Claude Science Item | Category | Claude Science Surface | Official Source |
|---|---|---|---|
| PubMed | Literature database | Biomedical literature search and retrieval. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Journals and preprint servers | Literature sources | Source access for scientific reading, citation, and review workflows. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| bioRxiv | Preprint connector | Life-sciences connector/example source for preprint discovery. | <https://claude.com/solutions/life-sciences> |
| ClinicalTrials.gov | Clinical trials database | Life-sciences connector/example source for trial lookup. | <https://claude.com/solutions/life-sciences> |
| Jupyter-style notebooks | Analysis environment | Notebook-style computational workflows in Claude Science. | <https://claude.com/product/claude-science> |
| Python | Programming/runtime | Code execution and scientific analysis workflows. | <https://claude.com/product/claude-science> |
| R | Programming/runtime | Statistical and scientific analysis workflows. | <https://claude.com/product/claude-science> |
| Shell workflows | Execution surface | Command-line scientific workflows. | <https://claude.com/product/claude-science> |
| SSH/HPC login nodes | Compute surface | Access to remote high-performance computing environments. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Modal | Compute surface | Cloud compute surface for science workloads. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| UniProt | Biology database | Protein sequence and annotation source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| PDB/RCSB | Structure database | Experimental biomolecular structure source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Ensembl | Genome database | Genome and gene annotation source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Reactome | Pathway database | Pathway and biological process source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| ClinVar | Variant database | Human variant interpretation source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| ChEMBL | Chemistry/bioactivity database | Bioactive molecule and assay source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| GEO | Omics database | Gene-expression and functional genomics source. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| 10x Genomics Cloud | Life-sciences connector | Single-cell and spatial omics workflow connector/example. | <https://claude.com/solutions/life-sciences> |
| Benchling | Life-sciences connector | Lab data, registry, and R&D workflow connector/example. | <https://claude.com/solutions/life-sciences> |
| NVIDIA BioNeMo Agent Toolkit | Agent/model toolkit | Toolkit layer for connecting scientific agents to BioNeMo services. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| NVIDIA BioNeMo | Biological foundation-model platform | Hosted/local model-service layer for biological model workflows. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Evo 2 | BioNeMo model | Genomic foundation model surfaced through the BioNeMo stack. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| Boltz-2 | BioNeMo model | Biomolecular complex and binding-affinity prediction model. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
| OpenFold3 | BioNeMo model | Biomolecular structure-prediction model. | <https://www.anthropic.com/news/claude-science-ai-workbench> |
