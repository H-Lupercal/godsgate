from __future__ import annotations

from unittest.mock import patch

import pytest

from bioagent.config import AlignmentSettings, GeneraxSettings, IqtreeSettings, ProfileHmmSettings
from bioagent.integrations.alignment import AlignmentController, AlignmentUnavailableError
from bioagent.integrations.generax import GeneraxController
from bioagent.integrations.hmmer_profile import ProfileHmmController
from bioagent.integrations.iqtree import IqtreeController
from bioagent.integrations.blast import BlastController
from bioagent.integrations.foldseek import FoldseekController
from bioagent.config import FoldseekSettings
from bioagent.pipeline.domains import DomainAnnotator
from bioagent.config import DomainSettings
from bioagent.models import SequenceRecord, SequenceType
from bioagent.config import BlastSettings


class FakeExecutor:
    def __init__(self, outputs: dict[str, dict[str, str]]) -> None:
        self.outputs = outputs
        self.calls: list[tuple[str, dict[str, str], dict[str, object]]] = []

    def execute(
        self,
        capability: str,
        inputs: dict[str, str],
        parameters: dict[str, object] | None = None,
    ) -> dict[str, str]:
        self.calls.append((capability, inputs, dict(parameters or {})))
        return dict(self.outputs[capability])


def test_alignment_uses_galaxy_without_subprocess() -> None:
    executor = FakeExecutor({"mafft": {"alignment": ">a\nMKT-\n>b\nMKTA\n"}})
    controller = AlignmentController(AlignmentSettings(enabled=True), executor=executor)  # type: ignore[arg-type]

    with patch("bioagent.integrations.alignment.subprocess.run", side_effect=AssertionError):
        result = controller.run([("a", "MKT"), ("b", "MKTA")], program="mafft")

    assert result.startswith(">a")
    assert executor.calls[0][0] == "mafft"


def test_clustalo_is_not_silently_substituted_with_mafft() -> None:
    executor = FakeExecutor({"mafft": {"alignment": "unused"}})
    controller = AlignmentController(AlignmentSettings(enabled=True), executor=executor)  # type: ignore[arg-type]

    with pytest.raises(AlignmentUnavailableError, match="exact hosted Clustal Omega"):
        controller.run([("a", "AAAA"), ("b", "AAAT")], program="clustalo")

    assert executor.calls == []


def test_iqtree_uses_galaxy_and_validates_newick() -> None:
    executor = FakeExecutor(
        {
            "iqtree": {
                "tree": "((a:0.1,b:0.1):0.2,c:0.3,d:0.4);\n",
                "report": "Best-fit model according to BIC: LG+G4\n",
            }
        }
    )
    controller = IqtreeController(
        IqtreeSettings(enabled=True, min_sequences=4),
        executor=executor,  # type: ignore[arg-type]
    )
    alignment = ">a\nMKT\n>b\nMKT\n>c\nMKT\n>d\nMKT\n"

    with patch("bioagent.integrations.iqtree.subprocess.run", side_effect=AssertionError):
        result = controller.run(alignment)

    assert result.newick.endswith(";")
    assert result.best_model == "LG+G4"
    assert result.program == "Galaxy IQ-TREE"


def test_hmmbuild_and_hmmsearch_use_two_galaxy_jobs() -> None:
    executor = FakeExecutor(
        {
            "hmmbuild": {"profile": "HMMER3/f\nNAME custom\n//\n"},
            "hmmsearch": {
                "table": "target - query - 1e-20 100.0 0.0 1e-20 100.0 0.0 1 1 1 1 1 1 1 1 description\n"
            },
        }
    )
    controller = ProfileHmmController(
        ProfileHmmSettings(enabled=True),
        executor=executor,  # type: ignore[arg-type]
    )

    with patch("bioagent.integrations.hmmer_profile.subprocess.run", side_effect=AssertionError):
        result = controller.build_and_search(
            ">a\nMKT\n>b\nMKT\n",
            sequences_fasta=">target\nMKT\n",
            profile_name="custom",
        )

    assert result.searched is True
    assert result.hits[0].target_name == "target"
    assert [call[0] for call in executor.calls] == ["hmmbuild", "hmmsearch"]


def test_generax_compatibility_name_uses_galaxy_executor() -> None:
    executor = FakeExecutor(
        {
            "generax": {
                "tree": "((g1,g2),g3);",
                "events": '{"duplications":1,"transfers":0,"losses":2}',
            }
        }
    )
    controller = GeneraxController(
        GeneraxSettings(enabled=True),
        executor=executor,  # type: ignore[arg-type]
    )

    with patch("bioagent.integrations.generax.subprocess.run", side_effect=AssertionError):
        result = controller.reconcile(
            ">g1\nMKT\n>g2\nMKT\n>g3\nMKT\n",
            "((s1,s2),s3);",
            {"g1": "s1", "g2": "s2", "g3": "s3"},
        )

    assert result.reconciled_gene_tree_newick.endswith(";")
    assert result.duplications == 1
    assert executor.calls[0][0] == "generax"


def test_all_blast_programs_use_galaxy_without_local_binary() -> None:
    output = "query\tP12345\t80.0\t20\t0\t0\t1\t20\t2\t21\t1e-20\t100.0\n"
    executor = FakeExecutor(
        {name: {"results": output} for name in ("blastn", "blastp", "blastx", "tblastn")}
    )
    controller = BlastController(BlastSettings(enabled=True), executor=executor)  # type: ignore[arg-type]

    with patch("bioagent.integrations.blast.subprocess.run", side_effect=AssertionError):
        for program in ("blastn", "blastp", "blastx", "tblastn"):
            hits = controller.run("MKTAYIAK" if program != "blastn" else "ACGTACGT", program, "nr")
            assert hits[0].accession == "P12345"
            assert hits[0].annotations["execution_backend"] == "galaxy"

    assert [call[0] for call in executor.calls] == ["blastn", "blastp", "blastx", "tblastn"]


def test_foldseek_remote_only_never_selects_local_database(tmp_path) -> None:
    database = tmp_path / "foldseek-db"
    database.write_text("fixture", encoding="utf-8")
    controller = FoldseekController(
        FoldseekSettings(
            enabled=True,
            target_database=str(database),
            remote_mode="fallback",
        ),
        remote_only=True,
    )

    with (
        patch.object(controller, "_local_binary_present", return_value=True),
        patch.object(controller, "_remote_search", return_value="remote") as remote,
        patch("bioagent.integrations.foldseek.subprocess.run", side_effect=AssertionError),
    ):
        result = controller.search("data_x\n_atom_site.id 1\n")

    assert result == "remote"
    remote.assert_called_once()


def test_domain_annotation_uses_hosted_interproscan() -> None:
    tsv = (
        "query\tmd5\t100\tPfam\tPF00001\tProtein kinase domain\t10\t80\t1e-20\tT\t2026-07-21\tIPR000719\tProtein kinase\n"
    )
    executor = FakeExecutor({"interproscan": {"domains": tsv}})
    annotator = DomainAnnotator(
        DomainSettings(enabled=True, heuristic_fallback=False),
        executor=executor,  # type: ignore[arg-type]
    )
    record = SequenceRecord(
        identifier="query",
        sequence="MKTAYIAKQRQISFVKSHFSRQ",
        sequence_type=SequenceType.PROTEIN,
    )

    with patch("bioagent.pipeline.domains.subprocess.run", side_effect=AssertionError):
        result = annotator.annotate(record, [])

    assert result[0].accession == "PF00001"
    assert result[0].start == 10
    assert result[0].end == 80
    assert result[0].evidence == "Galaxy InterProScan/Pfam"
