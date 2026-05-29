# Godsgate Run Audit

## Summary

- execution_summary_count: 740
- paper_count: 741
- pipeline_state_count: 758
- run_count: 1174
- state_count: 1174
- submission_readiness_count: 689

## Top Blocking Checks

- methods_complete: 591
- resolved_evidence_present: 442
- claims_supported: 418
- citations_valid: 379
- results_consistent: 77
- novelty_supported: 56
- reproducibility_complete: 4

## Top Blocking Reasons

- placeholder_dominated_evidence: 678
- minimum_relevant_resolved_sources: 614
- non_publication_blast_databases: 285
- blast_nt: 285
- blast_nr: 285
- pipeline_blocked_missing_prerequisites: 201
- pipeline_requested_but_not_executed: 117
- Provide a sequence, accession, gene target, or supported non-sequence input files for forced pipeline execution.: 114
- claims_supported: 107
- citations_valid: 107
- literature_database_bridge_missing: 103
- synthesis_novelty_claim_missing: 103
- missing Pfam-A.hmm: 102
- independent_source_support_missing: 99
- methods_complete: 88
- resolved_evidence_present: 87
- missing BLAST database: nt: 86
- missing BLAST database: nr: 86
- Galaxy API unavailable: 62
- results_consistent: 56

## Issues

### forced_pipeline_marked_no_pipeline_needed

- count: 137
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T060213Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T063047Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260520T180016Z
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260521T013538Z

### local_pipeline_missing_pipeline_state

- count: 12
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260521T020330Z
  - /home/neil/VSproj/godsgate/outputs/do-conserved-mammalian-fecal-micrornas-target-ba-20260515T071301Z

### not_ready_but_manuscript_like_paper

- count: 224
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z first_line="# Analyze this sequence as a novel antimicrobial peptide candidate and write a preprint-style paper with homology analysis: MKKLLPTAAAGLLLLAAQPAMA. Require BLAST evidence against public databases. If only seed/tiny/smoke-test databases are configured, Godsgate must block preprint readiness.: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T060213Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T063047Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260519T063226Z first_line="# Compare BRCA1 ortholog evidence across human, mouse, and zebrafish using online gene/protein databases, literature retrieval, and sequence similarity evidence.: An Online-First Computational Manuscript"
  - /home/neil/VSproj/godsgate/outputs/do-desiccation-induced-lncrnas-in-resurrection-p-20260518T070653Z first_line="# Do desiccation-induced lncRNAs in resurrection plants share conserved cis-regulatory motifs with stress-responsive lncRNAs in Hydra vulgaris, suggesting a convergent regulatory grammar underlying cellular survival across kingdoms?: An Online-First Computational Manuscript"

### organism_hint_crash_in_result_bundle

- count: 41
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/apoe-20260516T064307Z
  - /home/neil/VSproj/godsgate/outputs/apoe-20260516T083334Z
  - /home/neil/VSproj/godsgate/outputs/brca1-20260516T081641Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z

### pipeline_planned_not_executed

- count: 93
- examples:
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T050937Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T050945Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T052424Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T052429Z details={"branch": "nonsequence_pipeline_singlecell"}
  - /home/neil/VSproj/godsgate/outputs/single-cell-rna-seq-count-matrix-marker-gene-ana-20260518T054219Z details={"branch": "nonsequence_pipeline_singlecell"}

### readiness_true_but_blocked_paper

- count: 17
- examples:
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T020337Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T021143Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T022812Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T030726Z first_line="# Preprint Readiness Blocked"
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T065809Z first_line="# Preprint Readiness Blocked"

### ready_true_with_blocking_issues

- count: 15
- examples:
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T020337Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T021143Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T022812Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T030726Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}
  - /home/neil/VSproj/godsgate/outputs/find-literature-and-database-evidence-for-whethe-20260521T065809Z first_line="# Preprint Readiness Blocked" details={"blocking_issues": ["reproducibility_complete"], "blocking_readiness": []}

### research_state_missing_final_paper

- count: 57
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T063604Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z
  - /home/neil/VSproj/godsgate/outputs/bulk-rna-seq-count-matrix-drug-treated-versus-co-20260518T062211Z

### scaffold_template_text_leaked

- count: 301
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-this-sequence-as-a-novel-antimicrobial-p-20260520T062252Z first_line="# Analyze this sequence as a novel antimicrobial peptide candidate and write a preprint-style paper with homology analysis: MKKLLPTAAAGLLLLAAQPAMA. Require BLAST evidence against public databases. If only seed/tiny/smoke-test databases are configured, Godsgate must block preprint readiness.: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T171052Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T183853Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260513T184209Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}
  - /home/neil/VSproj/godsgate/outputs/can-conserved-coronavirus-accessory-proteins-be-20260519T060213Z first_line="# Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?: An Online-First Computational Manuscript" details={"markers": ["Required evidence:", "Citations routed to this section:", "Missing information or review notes:", "supports a structured manuscript output"]}

### sequence_gene_target_without_organism_hint

- count: 28
- examples:
  - /home/neil/VSproj/godsgate/outputs/analyze-cftr-modifier-genes-epithelial-stress-re-20260525T081832Z details={"query_override": "CFTR"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260525T081825Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234141Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/build-a-preprint-level-synthesis-around-tp53-met-20260527T234620Z details={"query_override": "TP53"}
  - /home/neil/VSproj/godsgate/outputs/compare-brca1-ortholog-evidence-across-human-mou-20260521T020330Z details={"query_override": "BRCA1"}

### sequence_novelty_language_in_final_paper

- count: 0

### traceback_in_result_bundle

- count: 0
