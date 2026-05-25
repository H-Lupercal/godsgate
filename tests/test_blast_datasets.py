from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import bioagent.datasets.blast as blast_datasets


class BlastDatasetTests(unittest.TestCase):
    def test_force_install_replaces_existing_seed_database_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-datasets-") as tempdir:
            root = Path(tempdir)
            seed_path = root / "nt_seed.fasta"
            seed_path.write_text(">seed\nACGT\n", encoding="utf-8")
            for suffix in (".nhr", ".nin", ".nsq"):
                (root / f"nt{suffix}").write_text("seed", encoding="utf-8")

            calls: list[tuple[str, Path, bool]] = []

            original_resolve = blast_datasets._resolve_update_blastdb_script
            original_run = blast_datasets._run_update_blastdb
            try:
                blast_datasets._resolve_update_blastdb_script = lambda explicit_path=None: "/tmp/update_blastdb.pl"  # type: ignore[assignment]

                def fake_run(update_blastdb: str, database: str, database_root: Path, decompress: bool = True) -> None:
                    calls.append((database, database_root, decompress))
                    for suffix in (".nhr", ".nin", ".nsq"):
                        (database_root / f"{database}{suffix}").write_text("full", encoding="utf-8")

                blast_datasets._run_update_blastdb = fake_run  # type: ignore[assignment]

                result = blast_datasets.bootstrap_blast_database(str(root), "nt", force=True)
            finally:
                blast_datasets._resolve_update_blastdb_script = original_resolve  # type: ignore[assignment]
                blast_datasets._run_update_blastdb = original_run  # type: ignore[assignment]

            self.assertTrue(result.ok)
            self.assertEqual(calls, [("nt", root, True)])
            self.assertFalse(seed_path.exists())
            self.assertIn(str(root / "nt.nhr"), result.files)

    def test_force_install_restores_existing_files_when_download_fails(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-datasets-") as tempdir:
            root = Path(tempdir)
            seed_path = root / "nt_seed.fasta"
            db_path = root / "nt.nhr"
            seed_path.write_text(">seed\nACGT\n", encoding="utf-8")
            db_path.write_text("seed-index", encoding="utf-8")

            original_resolve = blast_datasets._resolve_update_blastdb_script
            original_run = blast_datasets._run_update_blastdb
            try:
                blast_datasets._resolve_update_blastdb_script = lambda explicit_path=None: "/tmp/update_blastdb.pl"  # type: ignore[assignment]

                def fake_run(update_blastdb: str, database: str, database_root: Path, decompress: bool = True) -> None:
                    raise blast_datasets.BlastDatasetError("download failed")

                blast_datasets._run_update_blastdb = fake_run  # type: ignore[assignment]

                with self.assertRaises(blast_datasets.BlastDatasetError):
                    blast_datasets.bootstrap_blast_database(str(root), "nt", force=True)
            finally:
                blast_datasets._resolve_update_blastdb_script = original_resolve  # type: ignore[assignment]
                blast_datasets._run_update_blastdb = original_run  # type: ignore[assignment]

            self.assertEqual(seed_path.read_text(encoding="utf-8"), ">seed\nACGT\n")
            self.assertEqual(db_path.read_text(encoding="utf-8"), "seed-index")

    def test_update_blastdb_runs_from_database_root_without_out_option(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-datasets-") as tempdir:
            root = Path(tempdir)
            calls: list[dict[str, object]] = []

            original_run = blast_datasets.subprocess.run
            try:
                def fake_run(command, *, check, capture_output, text, cwd=None):
                    calls.append(
                        {
                            "command": command,
                            "check": check,
                            "capture_output": capture_output,
                            "text": text,
                            "cwd": cwd,
                        }
                    )
                    return SimpleNamespace(returncode=0, stdout="", stderr="")

                blast_datasets.subprocess.run = fake_run  # type: ignore[assignment]
                blast_datasets._run_update_blastdb("/tmp/update_blastdb.pl", "nt", root, decompress=True)
            finally:
                blast_datasets.subprocess.run = original_run  # type: ignore[assignment]

            self.assertEqual(calls[0]["command"], ["/tmp/update_blastdb.pl", "nt", "--decompress"])
            self.assertEqual(calls[0]["cwd"], str(root))


if __name__ == "__main__":
    unittest.main()
