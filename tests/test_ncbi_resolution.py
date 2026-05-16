from __future__ import annotations

import unittest

from bioagent.integrations.ncbi import NCBIClient
from bioagent.models import SequenceRecord, SequenceType


class NCBIResolutionTests(unittest.TestCase):
    def test_fetch_gene_symbol_prefers_full_length_non_partial_candidate(self) -> None:
        client = NCBIClient()
        client._esearch = lambda db, term, retmax=5: ["bad", "good"]  # type: ignore[method-assign]

        def fake_efetch(database: str, identifier: str) -> SequenceRecord | None:
            if identifier == "bad":
                return SequenceRecord(
                    identifier="3211419056",
                    sequence="WVDSTPPPGTRVRAVAIYKQSQHMTEVVRRCPHHERCSDSD",
                    sequence_type=SequenceType.PROTEIN,
                    source="NCBI",
                    annotations={"header": "YDH27063.1 tumor protein p53, partial [Homo sapiens]"},
                    metadata={"database": database},
                )
            return SequenceRecord(
                identifier="120407068",
                sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI"
                "EQWFTEDPGPDEAPRMPEAAPPVAPAPAAPTPAAPAPSWPLSSSVPSQKTYQGSYGFRLGFLHSGTAKSVT"
                "CTYSPALNKMFCQLAKTCPVQLWVDSTPPPGTRVRAMAIYKQSQHMTEVVRRCPHHERCSDSDGLAPPQHLIR"
                "VEGNLRVEYLDDRNTFRHSVVVPYEPPEVGSDCTTIHYNYMCNSSCMGGMNRRPILTIITLEDSSGNLLGRNS"
                "FEVRVCACPGRDRRTEEENLRKKGEPHHELPPGSTKRALPNNTSSSPQPKKKPLDGEYFTLQIRGRERFEMFRE"
                "LNEALELKDAQAGKEPGGSRAHSSHLKSKKGQSTSRHKKLMFKTEGPDSD",
                sequence_type=SequenceType.PROTEIN,
                source="NCBI",
                annotations={"header": "NP_000537.3 cellular tumor antigen p53 isoform a [Homo sapiens]"},
                metadata={"database": database},
            )

        client._efetch_fasta = fake_efetch  # type: ignore[method-assign]

        record = client.fetch_gene_symbol("TP53", "Homo_sapiens")

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.identifier, "120407068")
        self.assertEqual(record.annotations["gene_symbol"], "TP53")
        self.assertNotIn("partial", record.annotations["header"].lower())


if __name__ == "__main__":
    unittest.main()
