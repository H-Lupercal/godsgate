import unittest

from protein_function_agent.models.schemas import Evidence, RunOptions, ToolResult, now_utc
from protein_function_agent.services.hypothesis_service import HypothesisService, determine_closest_match
from protein_function_agent.services.reporting_service import ReportingService
from protein_function_agent.services.run_service import ProteinFunctionAgent
from protein_function_agent.services.scoring_service import ScoringService
from protein_function_agent.tools.homology import _parse_blast_xml
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool
from protein_function_agent.utils.labels import clean_label


PROTEIN = "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG"


class FamilyOnlyRouter:
    def __init__(self) -> None:
        self.classifier = ClassifySequenceTool()
        self.calls: list[str] = []

    def call(self, name: str, arguments: dict):
        self.calls.append(name)
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(name=name, ok=True, content={"hits": [_insulin_hit()], "search_metadata": {"rid": "rid"}})
        if name == "run_domain_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "domains": [
                        {
                            "id": "SIG001",
                            "name": "Signal peptide N-region",
                            "description": "Signal peptide feature",
                            "evidence_class": "preprocessing_or_localization_feature",
                        }
                    ],
                    "job": {"job_id": "job"},
                },
            )
        if name == "fetch_annotation_context":
            return ToolResult(name=name, ok=False, content={"annotations": []}, error="no annotation")
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=False, content={"papers": []}, error="not needed")
        return ToolResult(name=name, ok=False, content={}, error=f"unexpected tool {name}")


class InsulinRouter(FamilyOnlyRouter):
    def call(self, name: str, arguments: dict):
        if name != "fetch_annotation_context":
            return super().call(name, arguments)
        self.calls.append(name)
        return ToolResult(
            name=name,
            ok=True,
            content={
                "annotations": [
                    {
                        "source": "UniProtKB",
                        "primary_id": "P01308",
                        "name": "Insulin",
                        "organism": "Homo sapiens",
                        "function_comments": [
                            "Insulin decreases blood glucose concentration and increases cell permeability to monosaccharides, amino acids and fatty acids."
                        ],
                        "keywords": ["Hormone", "Secreted", "Glucose metabolism"],
                        "go_terms": [
                            {"id": "GO:0005179", "term": "F:hormone activity"},
                            {"id": "GO:0042593", "term": "P:glucose homeostasis"},
                        ],
                    }
                ]
            },
        )


class RefinementRegressionTests(unittest.TestCase):
    def test_family_identity_alone_does_not_produce_confident_result(self) -> None:
        router = FamilyOnlyRouter()
        report = ProteinFunctionAgent(router=router).analyze(  # type: ignore[arg-type]
            raw_input=PROTEIN,
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "abstained")
        self.assertGreaterEqual(report.confidence_by_kind["family"], 0.8)
        self.assertLess(report.confidence_by_kind["mechanistic_function"], 0.8)
        self.assertIn("Family assignment is strong", report.abstention_reason or "")

    def test_insulin_has_clean_mechanistic_and_role_hypotheses(self) -> None:
        router = InsulinRouter()
        report = ProteinFunctionAgent(router=router).analyze(  # type: ignore[arg-type]
            raw_input=PROTEIN,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )

        labels = [hypothesis.label for hypothesis in report.hypotheses]
        mechanistic = [hypothesis for hypothesis in report.hypotheses if hypothesis.kind == "mechanistic_function"]
        role = [hypothesis for hypothesis in report.hypotheses if hypothesis.kind == "organism_role"]

        self.assertEqual(report.status, "confident_result")
        self.assertTrue(any("insulin receptor signaling" in item.label for item in mechanistic))
        self.assertTrue(any("glucose homeostasis" in item.label for item in role))
        self.assertFalse(any("Signal peptide" in label for label in labels))
        self.assertFalse(any("RecName" in label or ">" in label for label in labels))
        self.assertEqual(report.closest_known_match.name, "Insulin Precursor")
        markdown = ReportingService().render_markdown(report)
        ranked_start = markdown.index("## 5. Ranked hypotheses")
        self.assertLess(
            markdown.index("Secreted peptide hormone", ranked_start),
            markdown.index("Similar to Insulin", ranked_start),
        )

    def test_homology_parser_returns_one_clean_record_for_concatenated_titles(self) -> None:
        xml = """<BlastOutput>
  <BlastOutput_iterations>
    <Iteration>
      <Iteration_query-len>70</Iteration_query-len>
      <Iteration_hits>
        <Hit>
          <Hit_id>sp|P01308|INS_HUMAN</Hit_id>
          <Hit_def>sp|P01308|INS_HUMAN RecName: Full=Insulin; Flags: Precursor OS=Homo sapiens OX=9606 GN=INS PE=1 SV=1 &gt;sp|G3Q4D9|INS_GORGO RecName: Full=Insulin OS=Gorilla gorilla</Hit_def>
          <Hit_accession>P01308</Hit_accession>
          <Hit_len>110</Hit_len>
          <Hit_hsps>
            <Hsp>
              <Hsp_bit-score>123.4</Hsp_bit-score>
              <Hsp_evalue>1.57e-76</Hsp_evalue>
              <Hsp_query-from>1</Hsp_query-from>
              <Hsp_query-to>70</Hsp_query-to>
              <Hsp_hit-from>1</Hsp_hit-from>
              <Hsp_hit-to>70</Hsp_hit-to>
              <Hsp_identity>70</Hsp_identity>
              <Hsp_align-len>70</Hsp_align-len>
            </Hsp>
          </Hit_hsps>
        </Hit>
      </Iteration_hits>
    </Iteration>
  </BlastOutput_iterations>
</BlastOutput>"""

        hits = _parse_blast_xml(xml)

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["accession"], "P01308")
        self.assertEqual(hits[0]["name"], "Insulin Precursor")
        self.assertEqual(hits[0]["organism"], "Homo sapiens")
        self.assertEqual(hits[0]["identity"], 100.0)
        self.assertEqual(hits[0]["coverage"], 100.0)
        self.assertNotIn("Gorilla", hits[0]["name"])

    def test_known_examples_synthesize_function_not_identity_labels(self) -> None:
        examples = [
            (
                "Cellular tumor antigen p53",
                "Acts as a tumor suppressor in many tumor types and induces growth arrest or apoptosis.",
                [{"id": "GO:0003700", "term": "F:DNA-binding transcription factor activity"}],
                "DNA-binding transcription factor",
            ),
            (
                "Hemoglobin subunit beta",
                "Involved in oxygen transport from the lung to the various peripheral tissues.",
                [{"id": "GO:0020037", "term": "F:heme binding"}],
                "Oxygen-binding heme protein",
            ),
        ]
        for name, comment, go_terms, expected in examples:
            with self.subTest(name=name):
                evidence = [
                    _evidence(
                        "hit",
                        "sequence_hit",
                        {"rank": 1, "accession": "X1", "name": name, "identity": 99.0, "coverage": 99.0, "e_value": 1e-80, "bit_score": 420},
                    ),
                    _evidence(
                        "ann",
                        "annotation",
                        {"name": name, "function_comments": [comment], "keywords": [], "go_terms": go_terms},
                    ),
                ]
                closest = determine_closest_match(resolved_entity=_resolved(), evidence=evidence)
                hypotheses = HypothesisService().generate(
                    resolved_entity=_resolved(),
                    evidence=evidence,
                    closest_match=closest,
                )
                scored = ScoringService().score(
                    hypotheses,
                    evidence=evidence,
                    resolved_entity=_resolved(),
                    threshold=0.8,
                    kind_thresholds={"family": 0.8, "mechanistic_function": 0.8, "organism_role": 0.6},
                )
                mechanistic_labels = [item.label for item in scored if item.kind == "mechanistic_function"]
                self.assertTrue(any(expected in label for label in mechanistic_labels))
                self.assertFalse(any(label == f"Likely {name}" for label in mechanistic_labels))

    def test_canonical_name_collapses_chain_noise(self) -> None:
        noisy = "Insulin Insulin B chain Insulin A chain Precursor"

        self.assertEqual(clean_label(noisy), "Insulin Precursor")

    def test_exact_self_match_is_not_scored_as_one_point_zero(self) -> None:
        evidence = [
            _evidence("hit", "sequence_hit", _insulin_hit()),
            _evidence(
                "ann",
                "annotation",
                {
                    "name": "Insulin",
                    "function_comments": ["Insulin decreases blood glucose concentration."],
                    "keywords": ["Hormone", "Secreted"],
                    "go_terms": [{"id": "GO:0005179", "term": "F:hormone activity"}],
                },
            ),
        ]
        closest = determine_closest_match(resolved_entity=_resolved(), evidence=evidence)
        hypotheses = HypothesisService().generate(
            resolved_entity=_resolved(),
            evidence=evidence,
            closest_match=closest,
        )

        scored = ScoringService().score(
            hypotheses,
            evidence=evidence,
            resolved_entity=_resolved(),
            threshold=0.8,
            kind_thresholds={"family": 0.8, "mechanistic_function": 0.8, "organism_role": 0.6},
        )
        top_mechanistic = max(
            (item for item in scored if item.kind == "mechanistic_function"),
            key=lambda item: item.confidence,
        )

        self.assertGreaterEqual(top_mechanistic.confidence, 0.8)
        self.assertLess(top_mechanistic.confidence, 1.0)

    def test_conflicting_top_hits_add_contradictions_and_lower_confidence(self) -> None:
        base_evidence = [
            _evidence("hit_insulin", "sequence_hit", _insulin_hit()),
            _evidence(
                "ann",
                "annotation",
                {
                    "name": "Insulin",
                    "function_comments": ["Insulin decreases blood glucose concentration."],
                    "keywords": ["Hormone", "Secreted"],
                    "go_terms": [{"id": "GO:0005179", "term": "F:hormone activity"}],
                },
            ),
        ]
        conflicting_evidence = base_evidence + [
            _evidence(
                "hit_hemo",
                "sequence_hit",
                {
                    "rank": 2,
                    "accession": "P68871",
                    "name": "Hemoglobin subunit beta",
                    "organism": "Homo sapiens",
                    "identity": 91.0,
                    "coverage": 96.0,
                    "e_value": 1e-60,
                    "bit_score": 380.0,
                },
            )
        ]

        base_confidence = _top_mechanistic_confidence(base_evidence)
        conflicting_hypotheses = _scored_hypotheses(conflicting_evidence)
        conflicting_mechanistic = max(
            (item for item in conflicting_hypotheses if item.kind == "mechanistic_function"),
            key=lambda item: item.confidence,
        )

        self.assertIn("hit_hemo", conflicting_mechanistic.contradicting_evidence_ids)
        self.assertLess(conflicting_mechanistic.confidence, base_confidence)

    def test_gfp_domain_evidence_generates_mechanistic_hypothesis_without_homology(self) -> None:
        evidence = [
            _evidence(
                "domain_gfp",
                "domain",
                {
                    "id": "IPR011584",
                    "name": "Green fluorescent protein",
                    "description": "GFP-like beta barrel domain with chromophore-forming residues",
                    "go_terms": [{"id": "GO:0008218", "term": "F:bioluminescence"}],
                },
            )
        ]
        closest = determine_closest_match(resolved_entity=_resolved(), evidence=evidence)
        hypotheses = HypothesisService().generate(
            resolved_entity=_resolved(),
            evidence=evidence,
            closest_match=closest,
        )
        scored = ScoringService().score(
            hypotheses,
            evidence=evidence,
            resolved_entity=_resolved(),
            threshold=0.8,
            kind_thresholds={"family": 0.8, "mechanistic_function": 0.8, "organism_role": 0.6},
        )

        mechanistic = [item for item in scored if item.kind == "mechanistic_function"]

        self.assertTrue(any("chromophore" in item.label for item in mechanistic))
        self.assertGreater(max(item.confidence for item in mechanistic), 0.2)


def _insulin_hit() -> dict:
    return {
        "rank": 1,
        "id": "P01308",
        "accession": "P01308",
        "name": clean_label(
            "sp|P01308|INS_HUMAN RecName: Full=Insulin; Flags: Precursor OS=Homo sapiens OX=9606 GN=INS PE=1 SV=1 >sp|G3Q4D9|INS_GORGO RecName: Full=Insulin OS=Gorilla gorilla"
        ),
        "organism": "Homo sapiens",
        "identity": 100.0,
        "identity_percent": 100.0,
        "coverage": 100.0,
        "query_coverage": 1.0,
        "e_value": 1e-90,
        "evalue": 1e-90,
        "bit_score": 410.0,
        "bitscore": 410.0,
        "raw_title": "sp|P01308|INS_HUMAN RecName: Full=Insulin; Flags: Precursor OS=Homo sapiens OX=9606 GN=INS PE=1 SV=1 >sp|G3Q4D9|INS_GORGO RecName: Full=Insulin OS=Gorilla gorilla",
    }


def _evidence(evidence_id: str, entity_type: str, content: dict) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type="tool" if entity_type == "sequence_hit" else "database",
        source_name="test",
        retrieved_at=now_utc(),
        entity_type=entity_type,  # type: ignore[arg-type]
        content=content,
        relevance_score=1.0,
        provenance={"tool": "test"},
    )


def _scored_hypotheses(evidence: list[Evidence]):
    closest = determine_closest_match(resolved_entity=_resolved(), evidence=evidence)
    hypotheses = HypothesisService().generate(
        resolved_entity=_resolved(),
        evidence=evidence,
        closest_match=closest,
    )
    return ScoringService().score(
        hypotheses,
        evidence=evidence,
        resolved_entity=_resolved(),
        threshold=0.8,
        kind_thresholds={"family": 0.8, "mechanistic_function": 0.8, "organism_role": 0.6},
    )


def _top_mechanistic_confidence(evidence: list[Evidence]) -> float:
    return max(
        (item for item in _scored_hypotheses(evidence) if item.kind == "mechanistic_function"),
        key=lambda item: item.confidence,
    ).confidence


def _resolved():
    from protein_function_agent.models.schemas import ResolvedEntity

    return ResolvedEntity(
        type="sequence_fragment",
        primary_id="sample",
        organism="Homo sapiens",
        symbol=None,
        sequence_type="protein",
        coding_status="coding",
        protein_sequence="M" * 100,
        nucleotide_sequence=None,
        is_partial=False,
        resolution_confidence=0.75,
    )


if __name__ == "__main__":
    unittest.main()
