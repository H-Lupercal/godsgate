from __future__ import annotations

import os

import pytest

from bioagent.config import Settings
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


pytestmark = pytest.mark.skipif(
    os.environ.get("GODSGATE_LIVE_GALAXY") != "1",
    reason="set GODSGATE_LIVE_GALAXY=1 to submit hosted Galaxy smoke jobs",
)


@pytest.fixture(scope="module")
def executor() -> GalaxyToolExecutor:
    settings = Settings.load("configs/system.toml")
    return GalaxyToolExecutor(settings)


def test_mafft_live(executor: GalaxyToolExecutor) -> None:
    output = executor.execute("mafft", {"sequences": ">a\nMKTAYIAK\n>b\nMKTAYVAK\n"})
    assert output["alignment"].count(">") == 2


def test_iqtree_live(executor: GalaxyToolExecutor) -> None:
    alignment = (
        ">a\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQANLKSN\n"
        ">b\nMKTAYIAKQRQISFVKSHFARQLEERLGLIEVQANLKSN\n"
        ">c\nMKTAYIAKQRQISFVKSHFSRQLEERLGLVEVQANLKSN\n"
        ">d\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQANLKAN\n"
    )
    output = executor.execute("iqtree", {"alignment": alignment})
    assert output["tree"].strip().endswith(";")


def test_hmmer_profile_live(executor: GalaxyToolExecutor) -> None:
    alignment = ">a\nMKTAYIAK\n>b\nMKTAYVAK\n"
    built = executor.execute("hmmbuild", {"alignment": alignment})
    searched = executor.execute(
        "hmmsearch",
        {"profile": built["profile"], "targets": ">target\nMKTAYIAK\n"},
    )
    assert built["profile"].startswith("HMMER3")
    assert searched["table"].strip()


def test_interproscan_pfam_live(executor: GalaxyToolExecutor) -> None:
    output = executor.execute(
        "interproscan",
        {
            "sequence": (
                ">HBB_HUMAN\n"
                "MVHLTPEEKSAVTALWGKVNVDEVGGEALGRLLVVYPWTQRFFESFGDLSTPDAVMGNPKV"
                "KAHGKKVLGAFSDGLAHLDNLKGTFATLSELHCDKLHVDPENFRLLGNVLVCVLAHHFGKEF"
                "TPPVQAAYQKVVAGVANALAHKYH\n"
            )
        },
    )
    assert output["domains"].strip()
