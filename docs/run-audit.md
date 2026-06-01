# Godsgate Run Audit

## Summary

- execution_summary_count: 816
- paper_count: 798
- pipeline_state_count: 810
- run_count: 1250
- state_count: 1250
- submission_readiness_count: 766

## Top Blocking Checks

- methods_complete: 647
- claims_supported: 519
- resolved_evidence_present: 501
- citations_valid: 489
- novelty_supported: 219
- results_consistent: 158
- reproducibility_complete: 3

## Top Blocking Reasons

- minimum_relevant_resolved_sources: 841
- placeholder_dominated_evidence: 815
- literature_database_bridge_missing: 408
- synthesis_novelty_claim_missing: 408
- non_publication_blast_databases: 407
- blast_nt: 407
- blast_nr: 407
- independent_source_support_missing: 400
- pipeline_blocked_missing_prerequisites: 369
- Provide a sequence, accession, gene target, or supported non-sequence input files for forced pipeline execution.: 162
- sequence_similarity_evidence_missing: 149
- missing Pfam-A.hmm: 126
- Galaxy API unavailable: 98
- No supported executable tool mapping is configured yet for the 'singlecell' non-sequence branch on Galaxy server 'base'.: 90
- claims_supported: 89
- citations_valid: 89
- missing BLAST database: nt: 86
- missing BLAST database: nr: 86
- methods_complete: 67
- resolved_evidence_present: 67

## Failure Classification

- expected_not_godsgate_bug: 131
- historical_fixed_or_stale_artifact: 156
- still_actionable: 572

## Issues

### forced_pipeline_marked_no_pipeline_needed

- count: 46
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T060213Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T063047Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260520T180016Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260521T013538Z
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260519T063226Z
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260520T180147Z
  - /home/neil/VSproj/godsgate/outputs/compare-cytochrome-c-oxidase-subunit-i-barcode-e-20260519T072140Z

### local_pipeline_missing_pipeline_state

- count: 13
- examples:
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/fecal-mirna-phage/run_artifacts
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260521T020330Z
  - /home/neil/VSproj/godsgate/outputs/do-conserved-mammalian-fecal-micrornas-target-ba-20260515T071301Z
  - /home/neil/VSproj/godsgate/outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260521T013849Z
  - /home/neil/VSproj/godsgate/outputs/use-yp-009724390-1-as-the-query-sequence-and-det-20260525T082417Z

### not_ready_but_manuscript_like_paper

- count: 174
- examples:
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/rna-virus-cap/do-the-genomic-rnas-or-cellular-mrnas-of-rna-vir-20260515T161757Z first_line="# Do the genomic RNAs or cellular mRNAs of RNA viruses have 5' caps? I understand that mRNA needs to have a 5\u2032 cap for translation. Are the mRNAs of RNA viruses capped and, if so, does this occur before or after entry into the host cell?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/debug_loops/tomato-stress-grn-20260518T051739Z/using-tomato-root-rna-seq-count-matrix-and-inter-20260518T051739Z first_line="# Using tomato root RNA-seq count matrix and interaction-network evidence, can controlled drought or salinity stress reveal condition-specific rewiring of conserved gene regulatory networks?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z first_line="# Analyze this sequence as a novel antimicrobial peptide candidate and write a preprint-style paper with homology analysis: MKKLLPTAAAGLLLLAAQPAMA. Require BLAST evidence against public databases. If only seed/tiny/smoke-test databases are configured, Godsgate must block preprint readiness.: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T060213Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T063047Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260519T063226Z first_line="# Compare BRCA1 ortholog evidence across human, mouse, and zebrafish using online gene/protein databases, literature retrieval, and sequence similarity evidence.: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/do-the-genomic-rnas-or-cellular-mrnas-of-rna-vir-20260515T161757Z first_line="# Do the genomic RNAs or cellular mRNAs of RNA viruses have 5' caps? I understand that mRNA needs to have a 5\u2032 cap for translation. Are the mRNAs of RNA viruses capped and, if so, does this occur before or after entry into the host cell?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260519T063234Z first_line="# Find literature and database evidence for whether ACE2 variation affects coronavirus host range, prioritizing resolved online sources over placeholder sources, and produce a cited research paper.: An Online-First Computational Manuscript"

### organism_hint_crash_in_result_bundle

- count: 66
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/apoe-20260516T064307Z
  - /home/neil/VSproj/godsgate/outputs/apoe-20260516T083334Z
  - /home/neil/VSproj/godsgate/outputs/brca1-20260516T081641Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234620Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234642Z first_line="# Preprint Readiness Blocked"

### pipeline_planned_not_executed

- count: 117
- examples:
  - /home/neil/VSproj/godsgate/debug_loops/tomato-stress-grn-20260518T051739Z/using-tomato-root-rna-seq-count-matrix-and-inter-20260518T051739Z details={"branch": "nonsequence_pipeline_unconfigured"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T050937Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T050945Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T052424Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T052429Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T054219Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T054242Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T054250Z details={"branch": "nonsequence_pipeline_singlecell"}

### readiness_true_but_blocked_paper

- count: 17
- examples:
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T020337Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T021143Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T022812Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T030726Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T065809Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T072610Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T074714Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260520T064941Z first_line="# Preprint Readiness Blocked"

### ready_true_with_blocking_issues

- count: 15
- examples:
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T020337Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T021143Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T022812Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T030726Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T065809Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T072610Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T074714Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260521T072318Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}

### research_state_missing_final_paper

- count: 51
- examples:
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/fecal-mirna-phage/run_artifacts
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T063604Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z
  - /home/neil/VSproj/godsgate/outputs/bulk-rna-seq-count-matrix-drug-treated-versus-co-20260518T062211Z
  - /home/neil/VSproj/godsgate/outputs/bulk-rna-seq-count-matrix-responder-versus-non-r-20260518T061600Z
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260521T020330Z

### scaffold_template_text_leaked

- count: 230
- examples:
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/gutmirna/do-host-derived-micrornas-mirnas-from-mammalian-20260513T210453Z first_line="# Do host-derived microRNAs (miRNAs) from mammalian intestinal epithelial cells or immune cells appear in gut metagenomic datasets at levels that correlate with shifts in bacteriophage (phage) composition and bacterial host abundance during major dietary transitions (for example carnivore \u2192 omnivore or fasting \u2192 feeding), suggesting a previously under-appreciated mechanism of host control over the gut virome?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/rna-virus-cap/do-the-genomic-rnas-or-cellular-mrnas-of-rna-vir-20260515T161757Z first_line="# Do the genomic RNAs or cellular mRNAs of RNA viruses have 5' caps? I understand that mRNA needs to have a 5\u2032 cap for translation. Are the mRNAs of RNA viruses capped and, if so, does this occur before or after entry into the host cell?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/debug_loops/godsgate_results/tomato-stress-grn first_line="# Can controlled environmental stress reveal condition-specific rewiring in conserved tomato root gene regulatory networks?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/debug_loops/tomato-stress-grn-20260518T051739Z/using-tomato-root-rna-seq-count-matrix-and-inter-20260518T051739Z first_line="# Using tomato root RNA-seq count matrix and interaction-network evidence, can controlled drought or salinity stress reveal condition-specific rewiring of conserved gene regulatory networks?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z first_line="# Analyze this sequence as a novel antimicrobial peptide candidate and write a preprint-style paper with homology analysis: MKKLLPTAAAGLLLLAAQPAMA. Require BLAST evidence against public databases. If only seed/tiny/smoke-test databases are configured, Godsgate must block preprint readiness.: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T171052Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T183853Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T184209Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}

### sequence_gene_target_without_organism_hint

- count: 53
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z details={"query_override": "CFTR"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234620Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234642Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234700Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234744Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260529T054251Z details={"query_override": "TP53"}

### sequence_novelty_language_in_final_paper

- count: 0

### traceback_in_result_bundle

- count: 0
