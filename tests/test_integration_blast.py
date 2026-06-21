from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import shutil
import subprocess
import tempfile
import unittest

from bioagent.config import BlastSettings
import bioagent.integrations.blast as blast_module
from bioagent.integrations.blast import BlastController, inspect_blast_database, probe_remote_blast_database
from bioagent.models import BlastHit
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.workflow.schema import RelaxedHitPolicy


class BlastIntegrationTests(unittest.TestCase):
    @unittest.skipIf(shutil.which("blastn") is None, "blastn not installed")
    @unittest.skipIf(shutil.which("makeblastdb") is None, "makeblastdb not installed")
    def test_blast_controller_runs_against_tiny_local_db(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-it-") as tempdir:
            root = Path(tempdir)
            db_fasta = root / "db.fasta"
            db_prefix = root / "tinydb"
            db_fasta.write_text(
                ">seq1\nACGTACGTACGTACGT\n>seq2\nACGTACGTAAAAACGT\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["makeblastdb", "-in", str(db_fasta), "-dbtype", "nucl", "-out", str(db_prefix)],
                check=True,
                capture_output=True,
                text=True,
            )
            controller = BlastController(
                BlastSettings(
                    enabled=True,
                    database_root=tempdir,
                    nt_database="tinydb",
                    max_target_seqs=5,
                    remote_mode="never",
                )
            )

            hits = controller.run("ACGTACGTACGTACGT", "blastn", "tinydb")

            self.assertTrue(hits)
            self.assertEqual(hits[0].accession, "seq1")

    def test_build_command_uses_short_query_tuning_only_for_short_blastn(self) -> None:
        controller = BlastController(BlastSettings(short_query_threshold=30, short_query_word_size=4))

        short_command = controller.build_command(
            sequence="ACGTACGTACGTACGT",
            program="blastn",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastn",
        )
        long_command = controller.build_command(
            sequence="ACGTACGTACGTACGTACGTACGTACGTACGT",
            program="blastn",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastn",
        )
        protein_command = controller.build_command(
            sequence="MKTAYIAKQ",
            program="blastp",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastp",
        )

        self.assertIn("blastn-short", short_command)
        self.assertIn("4", short_command)
        self.assertNotIn("blastn-short", long_command)
        self.assertNotIn("blastn-short", protein_command)

    def test_build_command_resolves_database_prefix_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-paths-") as tempdir:
            root = Path(tempdir)
            prefix = root / "tinydb"
            prefix.with_suffix(".nin").write_text("", encoding="utf-8")
            prefix.with_suffix(".nsq").write_text("", encoding="utf-8")
            literal = root / "literaldb"
            literal.mkdir()

            controller = BlastController(BlastSettings(database_root=tempdir))

            prefix_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="tinydb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )
            literal_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="literaldb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )
            external_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="externaldb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )

            self.assertEqual(prefix_command[prefix_command.index("-db") + 1], str(prefix))
            self.assertEqual(literal_command[literal_command.index("-db") + 1], str(literal))
            self.assertEqual(external_command[external_command.index("-db") + 1], "externaldb")

    def test_remote_command_uses_database_name_and_remote_flag(self) -> None:
        controller = BlastController(BlastSettings(remote_mode="always", max_target_seqs=5))

        command = controller.build_command(
            sequence="ACGTACGTACGTACGT",
            program="blastn",
            database_name="nt",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastn",
            remote=True,
        )

        self.assertIn("-remote", command)
        self.assertEqual(command[command.index("-db") + 1], "nt")
        self.assertNotIn("-num_threads", command)

    def test_resolve_backend_reports_backend_without_running_search(self) -> None:
        controller = BlastController(BlastSettings(remote_mode="always"))

        remote = controller.resolve_backend("nr")

        self.assertEqual(remote["backend"], "ncbi_remote_blast")
        self.assertEqual(remote["database"], "nr")
        self.assertFalse(remote["database_publication_ready"])

        original_inspect = blast_module.inspect_blast_database
        try:
            blast_module.inspect_blast_database = lambda database_root, database_name: {  # type: ignore[assignment]
                "query_ready": True,
                "scientific_quality": "full",
                "looks_like_smoke_test": False,
                "is_tiny": False,
            }
            local = BlastController(BlastSettings(remote_mode="fallback")).resolve_backend("nt")
        finally:
            blast_module.inspect_blast_database = original_inspect  # type: ignore[assignment]

        self.assertEqual(local["backend"], "local_blast")
        self.assertEqual(local["database"], "nt")
        self.assertTrue(local["database_publication_ready"])

    def test_remote_run_adds_hit_provenance(self) -> None:
        controller = BlastController(BlastSettings(remote_mode="always", max_target_seqs=5, remote_timeout_seconds=120))
        commands: list[list[str]] = []
        original_which = blast_module.shutil.which
        original_run = blast_module.subprocess.run
        try:
            blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastn" else None  # type: ignore[assignment]

            def fake_run(command, *, check, capture_output, text, timeout=None):
                commands.append(list(command))
                output_path = Path(command[command.index("-out") + 1])
                output_path.write_text(
                    "NM_001\tremote nucleotide hit\t99.0\t16\t100\t1e-20\t80\t9606\tHomo sapiens\n",
                    encoding="utf-8",
                )
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            blast_module.subprocess.run = fake_run  # type: ignore[assignment]

            hits = controller.run("ACGTACGTACGTACGT", "blastn", "nt")
        finally:
            blast_module.shutil.which = original_which  # type: ignore[assignment]
            blast_module.subprocess.run = original_run  # type: ignore[assignment]

        self.assertEqual(len(hits), 1)
        self.assertIn("-remote", commands[0])
        self.assertEqual(hits[0].annotations["execution_backend"], "ncbi_remote_blast")
        self.assertEqual(hits[0].annotations["database"], "nt")
        self.assertTrue(hits[0].annotations["remote"])

    def test_remote_probe_reports_success_without_requiring_hits(self) -> None:
        settings = BlastSettings(remote_mode="always", homology_remote_timeout_seconds=17)
        original_which = blast_module.shutil.which
        original_run = blast_module.subprocess.run
        try:
            blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastp" else None  # type: ignore[assignment]

            def fake_run(command, *, capture_output, text, timeout=None):
                self.assertEqual(timeout, 17)
                self.assertIn("-remote", command)
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            blast_module.subprocess.run = fake_run  # type: ignore[assignment]

            result = probe_remote_blast_database(settings, "blastp", "nr")
        finally:
            blast_module.shutil.which = original_which  # type: ignore[assignment]
            blast_module.subprocess.run = original_run  # type: ignore[assignment]

        self.assertTrue(result["verified"])
        self.assertEqual(result["probe_status"], "ok")
        self.assertEqual(result["hit_count"], 0)

    def test_remote_probe_reports_timeout_rpc_error_and_missing_binary(self) -> None:
        settings = BlastSettings(remote_mode="always", homology_remote_timeout_seconds=3)
        original_which = blast_module.shutil.which
        original_run = blast_module.subprocess.run
        try:
            blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastn" else None  # type: ignore[assignment]

            def timeout_run(command, *, capture_output, text, timeout=None):
                raise subprocess.TimeoutExpired(command, timeout)

            blast_module.subprocess.run = timeout_run  # type: ignore[assignment]
            timeout_result = probe_remote_blast_database(settings, "blastn", "nt")

            def rpc_run(command, *, capture_output, text, timeout=None):
                return SimpleNamespace(returncode=255, stdout="", stderr="Connection stream is in bad state (Blast4-request)")

            blast_module.subprocess.run = rpc_run  # type: ignore[assignment]
            rpc_result = probe_remote_blast_database(settings, "blastn", "nt")

            missing_binary_result = probe_remote_blast_database(settings, "blastp", "nr")
        finally:
            blast_module.shutil.which = original_which  # type: ignore[assignment]
            blast_module.subprocess.run = original_run  # type: ignore[assignment]

        self.assertEqual(timeout_result["probe_status"], "timeout")
        self.assertEqual(timeout_result["failure_category"], "timeout")
        self.assertEqual(rpc_result["probe_status"], "failed")
        self.assertEqual(rpc_result["failure_category"], "rpc_error")
        self.assertEqual(missing_binary_result["probe_status"], "missing_binary")

    def test_search_plan_records_search_level_provenance(self) -> None:
        engine = HomologySearchEngine(BlastSettings(parallel_variants=False, remote_mode="always"))
        hit = BlastHit(
            accession="NP_001",
            description="remote protein hit",
            organism="Example organism",
            identity=93.0,
            coverage=88.0,
            evalue=1e-30,
            bitscore=180.0,
            source_program="blastp",
            annotations={"execution_backend": "ncbi_remote_blast", "remote": True},
        )

        def fake_run(query_sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
            if program == "blastx":
                raise RuntimeError("blastx unavailable")
            return [hit]

        engine.controller.run = fake_run  # type: ignore[method-assign]
        engine.controller.resolve_backend = lambda database_name: {  # type: ignore[method-assign]
            "backend": "ncbi_remote_blast",
            "database": database_name,
            "database_publication_ready": False,
        }

        result = engine.search_plan(
            [
                {"program": "blastp", "database": "nr", "query_sequence": "MKTAYIAKQ"},
                {"program": "blastx", "database": "nr", "query_sequence": "ATGAAGACG"},
            ],
            RelaxedHitPolicy(),
        )

        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["error_kinds"], {"blastx": "error"})
        self.assertEqual(result["search_provenance"][0]["program"], "blastp")
        self.assertEqual(result["search_provenance"][0]["database"], "nr")
        self.assertEqual(result["search_provenance"][0]["backend"], "ncbi_remote_blast")
        self.assertFalse(result["search_provenance"][0]["database_publication_ready"])
        self.assertEqual(result["search_provenance"][0]["scientific_quality"], "unknown")
        self.assertTrue(result["search_provenance"][0]["completed"])
        self.assertEqual(result["search_provenance"][0]["hit_count"], 1)
        self.assertIsNone(result["search_provenance"][0]["error"])
        self.assertIsNone(result["search_provenance"][0]["error_kind"])
        self.assertTrue(result["search_provenance"][0]["command"])
        self.assertEqual(result["search_provenance"][1]["program"], "blastx")
        self.assertEqual(result["search_provenance"][1]["database"], "nr")
        self.assertEqual(result["search_provenance"][1]["backend"], "ncbi_remote_blast")
        self.assertFalse(result["search_provenance"][1]["database_publication_ready"])
        self.assertEqual(result["search_provenance"][1]["scientific_quality"], "unknown")
        self.assertFalse(result["search_provenance"][1]["completed"])
        self.assertEqual(result["search_provenance"][1]["hit_count"], 0)
        self.assertEqual(result["search_provenance"][1]["error"], "blastx unavailable")
        self.assertEqual(result["search_provenance"][1]["error_kind"], "error")
        self.assertTrue(result["search_provenance"][1]["command"])

    def test_inspect_database_finds_blastdbcmd_next_to_blast_tools(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blastdbcmd-") as tempdir:
            root = Path(tempdir)
            bin_dir = root / "bin"
            db_root = root / "db"
            bin_dir.mkdir()
            db_root.mkdir()
            for suffix in (".nhr", ".nin", ".nsq"):
                (db_root / f"nt{suffix}").write_text("db", encoding="utf-8")
            blastn = bin_dir / "blastn"
            blastn.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            blastn.chmod(0o755)
            blastdbcmd = bin_dir / "blastdbcmd"
            blastdbcmd.write_text(
                "#!/bin/sh\n"
                "printf 'Database: %s\\n\\t10,001 sequences; 1,000,000 total bases\\n' \"$3\"\n",
                encoding="utf-8",
            )
            blastdbcmd.chmod(0o755)

            original_which = blast_module.shutil.which
            try:
                def fake_which(binary: str) -> str | None:
                    if binary == "blastdbcmd":
                        return None
                    if binary == "blastn":
                        return str(blastn)
                    return None

                blast_module.shutil.which = fake_which  # type: ignore[assignment]
                metadata = inspect_blast_database(str(db_root), "nt")
            finally:
                blast_module.shutil.which = original_which  # type: ignore[assignment]

            self.assertIsNotNone(metadata)
            self.assertEqual(metadata["scientific_quality"], "full")
            self.assertTrue(metadata["query_ready"])


if __name__ == "__main__":
    unittest.main()
