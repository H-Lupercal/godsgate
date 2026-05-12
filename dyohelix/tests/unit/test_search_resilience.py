import unittest

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import RunOptions, ToolResult
from protein_function_agent.services.run_service import ProteinFunctionAgent
from protein_function_agent.tools.homology import RunHomologySearchTool
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool


P53_FRAGMENT = "LSPLPSQAMDDLMLSPDDIEQWFTEDPGPDEAPRMPEAAPRVAPAPAA"
HEMOGLOBIN_RNA_FRAGMENT = (
    "AUGGUGCACCUCACUGAUGCUGAGAAGUCUGCUGUGACUGCCCUCUGGGGCAAGGUG"
    "AACGUGGAUGAAGUUGGUGGUGAGGCCCUUGGGCAG"
)
POLY_Q = "QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ"
MOUSE_HBB = "MVHLTDAEKSAVTALWGKVNVDEVGGEALGRLLVVYPWTQRFFDSFGNLSSASAIMGNPKVKAHGKKVITAFNEGLNHLDSLKGTFATLSELHCDKLHVDPENFRLLGNVLVCVLAHHFGKEFTPQVQAAYQKVVAGVANALAHKYH"
KRAS = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAG"


class SearchResilienceTests(unittest.TestCase):
    def test_homology_tool_records_timeout_retry_and_fallback(self) -> None:
        tool = _TimeoutThenFallbackHomologyTool()

        result = tool.run(
            sequence="M" * 80,
            sequence_type="protein",
            search_strategy="blastp_swissprot_broad",
        )

        self.assertTrue(result.ok)
        event_names = [item["event"] for item in result.content["trace_events"]]
        self.assertIn("search_started", event_names)
        self.assertIn("search_timeout_reached", event_names)
        self.assertIn("search_retry_triggered", event_names)
        self.assertIn("search_fallback_triggered", event_names)
        self.assertIn("search_completed", event_names)
        self.assertIn("search_provider_exhausted", event_names)
        runs = result.content["search_metadata"]["runs"]
        self.assertEqual(runs[0]["outcome"], "timeout")
        self.assertEqual(runs[-1]["outcome"], "success")

    def test_homology_tool_reports_inconclusive_when_all_providers_timeout(self) -> None:
        tool = _AlwaysTimeoutHomologyTool()

        result = tool.run(
            sequence="M" * 80,
            sequence_type="protein",
            search_strategy="blastp_swissprot_broad",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.content["failure_category"], "search_timeout")
        self.assertEqual(result.content["search_metadata"]["final_outcome"], "search_timeout")
        event_names = [item["event"] for item in result.content["trace_events"]]
        self.assertIn("search_provider_exhausted", event_names)
        self.assertIn("search_inconclusive", event_names)

    def test_timeout_path_is_surfaced_explicitly_in_final_report(self) -> None:
        report = ProteinFunctionAgent(router=_TimeoutRouter()).analyze(  # type: ignore[arg-type]
            raw_input=MOUSE_HBB,
            organism_hint="Mus musculus",
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.failure_category, "search_timeout")
        self.assertIn("timed out", report.abstention_reason or "")
        self.assertIn("timed out", report.outcome_explanation or "")
        self.assertTrue(any(item.event == "search_timeout_reached" for item in report.trace))
        self.assertTrue(any(item.event == "search_timeout" for item in report.trace))
        self.assertTrue(report.fallback_used)
        self.assertIn("search_timeout", report.search_summary["final_outcome"])
        self.assertEqual(report.search_summary["timeout_subtype"], "search_timeout_no_evidence")
        self.assertEqual(report.search_evidence_state, "none")
        self.assertIn("InterProScan/domain", report.search_provider_sequence)

    def test_near_success_timeout_triggers_rescue_logic(self) -> None:
        report = ProteinFunctionAgent(router=_NearSuccessTimeoutRescueInsufficientRouter()).analyze(  # type: ignore[arg-type]
            raw_input=P53_FRAGMENT,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=1, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.failure_category, "search_timeout")
        self.assertEqual(report.search_evidence_state, "partial")
        self.assertEqual(report.search_summary["timeout_subtype"], "search_timeout_near_success")
        self.assertTrue(any(item.event == "near_success_detected" for item in report.trace))
        self.assertTrue(any(item.event == "rescue_started" for item in report.trace))
        self.assertTrue(any(item.event == "rescue_tool_called" for item in report.trace))

    def test_near_success_rescue_can_push_case_over_threshold(self) -> None:
        report = ProteinFunctionAgent(router=_NearSuccessTimeoutRescueSuccessRouter()).analyze(  # type: ignore[arg-type]
            raw_input=KRAS,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=1, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "confident_result")
        self.assertIsNone(report.failure_category)
        self.assertEqual(report.search_evidence_state, "partial")
        self.assertTrue(any(item.event == "near_success_detected" for item in report.trace))
        self.assertTrue(any(item.event == "rescue_completed" for item in report.trace))
        self.assertGreaterEqual(report.confidence_by_kind["mechanistic_function"], 0.8)

    def test_near_success_rescue_insufficient_reports_specific_timeout(self) -> None:
        report = ProteinFunctionAgent(router=_NearSuccessTimeoutRescueInsufficientRouter()).analyze(  # type: ignore[arg-type]
            raw_input=P53_FRAGMENT,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=1, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.failure_category, "search_timeout")
        self.assertIn("Near-success", report.abstention_reason or "")
        self.assertIn("Near-success", report.outcome_explanation or "")
        self.assertEqual(report.search_summary["timeout_subtype"], "search_timeout_near_success")

    def test_timeout_and_domain_fallback_failure_are_distinguishable(self) -> None:
        report = ProteinFunctionAgent(router=_TimeoutFallbackFailRouter()).analyze(  # type: ignore[arg-type]
            raw_input=MOUSE_HBB,
            organism_hint="Mus musculus",
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.failure_category, "search_timeout")
        self.assertTrue(report.search_summary["timeout"])
        self.assertTrue(report.search_summary["fallback_used"])
        self.assertTrue(any(item.event == "search_fallback_failed" for item in report.trace))

    def test_fragment_with_weak_blast_uses_domain_fallback_evidence(self) -> None:
        report = ProteinFunctionAgent(router=_WeakBlastUsefulDomainRouter()).analyze(  # type: ignore[arg-type]
            raw_input=P53_FRAGMENT,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertTrue(report.fallback_used)
        self.assertEqual(report.search_summary["domain_evidence_classes"].get("core_functional_domain"), 1)
        self.assertGreater(report.confidence_by_kind["mechanistic_function"], 0.3)
        self.assertLess(report.confidence_by_kind["mechanistic_function"], 0.8)
        self.assertEqual(report.status, "abstained")

    def test_partial_p53_fragment_yields_mechanistic_reasoning(self) -> None:
        report = ProteinFunctionAgent(router=_PartialP53AnnotatedRouter()).analyze(  # type: ignore[arg-type]
            raw_input=P53_FRAGMENT,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        mechanistic = [item for item in report.hypotheses if item.kind == "mechanistic_function"]
        self.assertTrue(mechanistic)
        self.assertTrue(any("DNA-binding transcription factor" in item.label for item in mechanistic))
        self.assertIn("p53", (report.closest_known_match.name or "").lower())
        self.assertNotEqual(report.closest_known_match.name, "raw protein sequence")
        self.assertIn(
            "fragment-aware",
            " ".join(report.next_recommended_evidence).lower(),
        )
        self.assertEqual(report.status, "abstained")
        self.assertGreater(report.confidence_by_kind["family"], 0.5)
        self.assertGreater(report.confidence_by_kind["mechanistic_function"], 0.55)
        self.assertLess(report.confidence_by_kind["mechanistic_function"], 0.8)

    def test_partial_rna_hemoglobin_fragment_stays_strictly_abstained_with_fragment_guidance(self) -> None:
        report = ProteinFunctionAgent(router=_HemoglobinRnaFragmentRouter()).analyze(  # type: ignore[arg-type]
            raw_input=HEMOGLOBIN_RNA_FRAGMENT,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.sample_summary.sequence_type, "rna")
        self.assertEqual(report.failure_category, "insufficient_mechanistic_evidence")
        self.assertGreater(report.confidence_by_kind["family"], 0.5)
        self.assertGreater(report.confidence_by_kind["mechanistic_function"], 0.55)
        self.assertLess(report.confidence_by_kind["mechanistic_function"], 0.8)
        self.assertIn("fragment-aware", " ".join(report.next_recommended_evidence).lower())

    def test_poly_q_sequence_still_strictly_abstains(self) -> None:
        report = ProteinFunctionAgent(router=_LowInformationRouter()).analyze(  # type: ignore[arg-type]
            raw_input=POLY_Q,
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertEqual(report.failure_category, "insufficient_homology")
        self.assertLess(report.confidence_by_kind["mechanistic_function"], 0.5)
        self.assertFalse([item for item in report.hypotheses if item.kind == "mechanistic_function"])
        self.assertFalse(any(item.event == "near_success_detected" for item in report.trace))

    def test_mouse_hemoglobin_timeout_is_not_reported_as_biological_ambiguity(self) -> None:
        report = ProteinFunctionAgent(router=_TimeoutRouter()).analyze(  # type: ignore[arg-type]
            raw_input=MOUSE_HBB,
            organism_hint="Mus musculus",
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertEqual(report.failure_category, "search_timeout")
        self.assertNotEqual(report.failure_category, "insufficient_mechanistic_evidence")
        self.assertIn("search failure", report.outcome_explanation or "")


class _BaseRouter:
    def __init__(self) -> None:
        self.classifier = ClassifySequenceTool()

    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        return ToolResult(name=name, ok=False, content={}, error=f"unexpected tool {name}")


class _TimeoutRouter(_BaseRouter):
    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=False,
                content={
                    "failure_category": "search_timeout",
                    "trace_events": [
                        {"event": "search_started", "summary": "Started BLAST search.", "parameters": {"database": "nr"}},
                        {"event": "search_poll", "summary": "Polling remote BLAST job.", "parameters": {"poll_attempt": 1}},
                        {"event": "search_timeout", "summary": "BLAST timeout reached.", "parameters": {"database": "nr"}},
                        {"event": "search_timeout_reached", "summary": "BLAST timeout reached.", "parameters": {"database": "nr"}},
                        {"event": "search_fallback_triggered", "summary": "Fallback triggered, but no alternate provider succeeded.", "parameters": {"database": "swissprot"}},
                        {"event": "search_final_outcome", "summary": "Final BLAST search outcome: search_timeout.", "parameters": {"failure_category": "search_timeout"}},
                    ],
                    "search_metadata": {
                        "final_outcome": "search_timeout",
                        "runs": [{"database": "nr", "outcome": "timeout"}],
                    },
                },
                error="BLAST did not finish within 90 seconds",
            )
        if name == "run_domain_search":
            return ToolResult(name=name, ok=True, content={"domains": [], "job": {"job_id": "none"}})
        if name == "fetch_annotation_context":
            return ToolResult(name=name, ok=True, content={"annotations": []})
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _TimeoutFallbackFailRouter(_TimeoutRouter):
    def call(self, name: str, arguments: dict):
        if name == "run_domain_search":
            return ToolResult(name=name, ok=False, content={"domains": []}, error="InterProScan timeout")
        return super().call(name, arguments)


class _NearSuccessTimeoutRescueInsufficientRouter(_BaseRouter):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[str] = []

    def call(self, name: str, arguments: dict):
        self.calls.append(name)
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=False,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P04637",
                            "accession": "P04637",
                            "name": "Cellular tumor antigen p53",
                            "organism": "Homo sapiens",
                            "identity": 88.0,
                            "identity_percent": 88.0,
                            "coverage": 60.0,
                            "query_coverage": 0.60,
                            "alignment_length": 52,
                            "e_value": 1e-25,
                            "bit_score": 180.0,
                        }
                    ],
                    "failure_category": "search_timeout",
                    "trace_events": [
                        {"event": "search_started", "summary": "Started fragment BLAST.", "parameters": {"database": "nr"}},
                        {"event": "search_poll", "summary": "Polling remote BLAST job.", "parameters": {"poll_attempt": 1}},
                        {"event": "search_timeout", "summary": "BLAST timeout reached after partial hits.", "parameters": {"database": "nr"}},
                    ],
                    "search_metadata": {
                        "provider": "NCBI BLAST/nr",
                        "final_outcome": "search_timeout",
                        "runs": [{"database": "nr", "outcome": "timeout"}],
                    },
                },
                error="BLAST timed out after returning partial hits",
            )
        if name == "run_domain_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "domains": [
                        {
                            "id": "IPR027417",
                            "name": "P-loop containing nucleoside triphosphate hydrolase",
                            "description": "NTP hydrolase fold supporting small GTPase activity",
                            "go_terms": [{"id": "GO:0005525", "term": "F:GTP binding"}],
                            "evidence_class": "core_functional_domain",
                        }
                    ],
                    "job": {"job_id": "p-loop"},
                },
            )
        if name == "fetch_annotation_context":
            return ToolResult(name=name, ok=True, content={"annotations": []})
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _NearSuccessTimeoutRescueSuccessRouter(_BaseRouter):
    def __init__(self) -> None:
        super().__init__()
        self.annotation_calls = 0
        self.homology_calls = 0

    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            self.homology_calls += 1
            return ToolResult(
                name=name,
                ok=False,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P01116",
                            "accession": "P01116",
                            "name": "GTPase KRas",
                            "organism": "Homo sapiens",
                            "identity": 98.0,
                            "identity_percent": 98.0,
                            "coverage": 96.0,
                            "query_coverage": 0.96,
                            "alignment_length": 62,
                            "e_value": 1e-70,
                            "bit_score": 410.0,
                        }
                    ],
                    "failure_category": "search_timeout",
                    "trace_events": [
                        {"event": "search_started", "summary": "Started BLAST.", "parameters": {"database": "nr"}},
                        {"event": "search_timeout", "summary": "BLAST timeout reached after partial hits.", "parameters": {"database": "nr"}},
                    ],
                    "search_metadata": {
                        "provider": "NCBI BLAST/nr",
                        "final_outcome": "search_timeout",
                        "runs": [{"database": "nr", "outcome": "timeout"}],
                    },
                },
                error="BLAST timed out after returning partial hits",
            )
        if name == "run_domain_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "domains": [
                        {
                            "id": "IPR027417",
                            "name": "P-loop containing nucleoside triphosphate hydrolase",
                            "description": "NTP hydrolase fold supporting small GTPase activity",
                            "go_terms": [{"id": "GO:0005525", "term": "F:GTP binding"}],
                            "evidence_class": "core_functional_domain",
                        }
                    ],
                    "job": {"job_id": "p-loop"},
                },
            )
        if name == "fetch_annotation_context":
            self.annotation_calls += 1
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "annotations": [
                        {
                            "source": "UniProtKB",
                            "primary_id": "P01116",
                            "name": "GTPase KRas",
                            "organism": "Homo sapiens",
                            "function_comments": [
                                "Ras proteins bind GDP/GTP and possess intrinsic GTPase activity."
                            ],
                            "keywords": ["GTP-binding", "Signal transduction"],
                            "go_terms": [
                                {"id": "GO:0005525", "term": "F:GTP binding"},
                                {"id": "GO:0003924", "term": "F:GTPase activity"},
                            ],
                        }
                    ]
                },
            )
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _PartialP53Router(_BaseRouter):
    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P04637",
                            "accession": "P04637",
                            "name": "Cellular tumor antigen p53",
                            "organism": "Homo sapiens",
                            "identity": 87.0,
                            "identity_percent": 87.0,
                            "coverage": 38.0,
                            "query_coverage": 0.38,
                            "alignment_length": 58,
                            "e_value": 1e-24,
                            "bit_score": 145.0,
                        }
                    ],
                    "search_metadata": {"rid": "p53-rid"},
                },
            )
        if name == "run_domain_search":
            return ToolResult(name=name, ok=True, content={"domains": [], "job": {"job_id": "none"}})
        if name == "fetch_annotation_context":
            return ToolResult(name=name, ok=True, content={"annotations": []})
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _WeakBlastUsefulDomainRouter(_PartialP53Router):
    def call(self, name: str, arguments: dict):
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P04637",
                            "accession": "P04637",
                            "name": "Cellular tumor antigen p53",
                            "organism": "Homo sapiens",
                            "identity": 54.0,
                            "identity_percent": 54.0,
                            "coverage": 31.0,
                            "query_coverage": 0.31,
                            "alignment_length": 46,
                            "e_value": 1e-10,
                            "bit_score": 78.0,
                        }
                    ],
                    "search_metadata": {"rid": "weak-p53-rid", "provider": "NCBI BLAST/nr"},
                },
            )
        if name == "run_domain_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "domains": [
                        {
                            "id": "IPR008967",
                            "name": "p53 DNA-binding domain",
                            "description": "Core DNA-binding domain of p53-like transcription factors",
                            "go_terms": [{"id": "GO:0003700", "term": "F:DNA-binding transcription factor activity"}],
                            "evidence_class": "core_functional_domain",
                        }
                    ],
                    "job": {"job_id": "domain-fallback"},
                },
            )
        return super().call(name, arguments)


class _PartialP53AnnotatedRouter(_PartialP53Router):
    def call(self, name: str, arguments: dict):
        if name == "fetch_annotation_context":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "annotations": [
                        {
                            "source": "UniProtKB",
                            "primary_id": "P04637",
                            "name": "Cellular tumor antigen p53",
                            "organism": "Homo sapiens",
                            "function_comments": [
                                "Acts as a tumor suppressor in many tumor types and induces growth arrest or apoptosis."
                            ],
                            "keywords": ["DNA-binding", "Transcription regulation"],
                            "go_terms": [
                                {"id": "GO:0003700", "term": "F:DNA-binding transcription factor activity"}
                            ],
                        }
                    ]
                },
            )
        return super().call(name, arguments)


class _HemoglobinRnaFragmentRouter(_BaseRouter):
    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P68871",
                            "accession": "P68871",
                            "name": "Hemoglobin subunit beta",
                            "organism": "Homo sapiens",
                            "identity": 76.4,
                            "identity_percent": 76.4,
                            "coverage": 57.0,
                            "query_coverage": 0.57,
                            "alignment_length": 68,
                            "e_value": 1e-30,
                            "bit_score": 230.0,
                        }
                    ],
                    "search_metadata": {"rid": "hbb-rna-fragment"},
                },
            )
        if name == "run_domain_search":
            return ToolResult(name=name, ok=True, content={"domains": [], "job": {"job_id": "none"}})
        if name == "fetch_annotation_context":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "annotations": [
                        {
                            "source": "UniProtKB",
                            "primary_id": "P68871",
                            "name": "Hemoglobin subunit beta",
                            "organism": "Homo sapiens",
                            "function_comments": [
                                "Involved in oxygen transport from the lung to the various peripheral tissues."
                            ],
                            "keywords": ["Transport", "Heme"],
                            "go_terms": [{"id": "GO:0020037", "term": "F:heme binding"}],
                        }
                    ]
                },
            )
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _LowInformationRouter(_BaseRouter):
    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=False,
                content={
                    "failure_category": "insufficient_homology",
                    "search_metadata": {"final_outcome": "insufficient_homology", "runs": [{"database": "nr", "outcome": "no_hits"}]},
                    "trace_events": [
                        {"event": "search_started", "summary": "Started BLAST search.", "parameters": {"database": "nr"}},
                        {"event": "search_final_outcome", "summary": "Final BLAST search outcome: insufficient_homology.", "parameters": {"failure_category": "insufficient_homology"}},
                    ],
                },
                error="BLAST completed with no hits",
            )
        if name == "run_domain_search":
            return ToolResult(name=name, ok=True, content={"domains": [], "job": {"job_id": "none"}})
        if name == "fetch_annotation_context":
            return ToolResult(name=name, ok=True, content={"annotations": []})
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return super().call(name, arguments)


class _TimeoutThenFallbackHomologyTool(RunHomologySearchTool):
    def __init__(self) -> None:
        super().__init__(
            config=AgentConfig(
                ncbi_email="test@example.com",
                blast_max_wait_seconds=5,
                blast_poll_seconds=1,
                blast_retry_count=1,
            )
        )
        self._submit_calls = 0

    def _submit(self, *, program: str, database: str, sequence: str, hitlist_size: int, expect: float):
        self._submit_calls += 1
        return f"{database}-{self._submit_calls}", 1

    def _poll_and_fetch(self, rid: str, *, estimated_seconds: int | None = None):
        if rid.startswith("swissprot"):
            raise TimeoutError("BLAST did not finish within 5 seconds")
        return (
            """<BlastOutput><BlastOutput_iterations><Iteration><Iteration_query-len>80</Iteration_query-len><Iteration_hits><Hit><Hit_id>sp|P68871|HBB_HUMAN</Hit_id><Hit_def>Hemoglobin subunit beta OS=Homo sapiens</Hit_def><Hit_accession>P68871</Hit_accession><Hit_len>147</Hit_len><Hit_hsps><Hsp><Hsp_bit-score>220.0</Hsp_bit-score><Hsp_evalue>1e-40</Hsp_evalue><Hsp_query-from>5</Hsp_query-from><Hsp_query-to>78</Hsp_query-to><Hsp_hit-from>2</Hsp_hit-from><Hsp_hit-to>75</Hsp_hit-to><Hsp_identity>62</Hsp_identity><Hsp_align-len>74</Hsp_align-len></Hsp></Hit_hsps></Hit></Iteration_hits></Iteration></BlastOutput_iterations></BlastOutput>""",
            [{"event": "search_poll", "summary": f"Polled BLAST RID {rid}.", "parameters": {"rid": rid, "poll_attempt": 1}}],
        )


class _AlwaysTimeoutHomologyTool(_TimeoutThenFallbackHomologyTool):
    def _poll_and_fetch(self, rid: str, *, estimated_seconds: int | None = None):
        raise TimeoutError("BLAST did not finish within 5 seconds")


if __name__ == "__main__":
    unittest.main()
