from __future__ import annotations

from bioagent.databases.domains.cdd import CDDConnector
from bioagent.databases.domains.pfam import PfamConnector
from bioagent.databases.domains.prosite import PROSITEConnector
from bioagent.databases.domains.smart import SMARTConnector
from bioagent.databases.domains.tigrfams import TIGRFAMsConnector
from bioagent.databases.ensembl.client import EnsemblConnector
from bioagent.databases.ensembl.genomes import EnsemblGenomesConnector
from bioagent.databases.expression.arrayexpress import ArrayExpressConnector
from bioagent.databases.expression.geo import GEOConnector
from bioagent.databases.genome_browsers.ucsc import UCSCConnector
from bioagent.databases.interactions.biogrid import BioGRIDConnector
from bioagent.databases.interactions.string import STRINGConnector
from bioagent.databases.ncbi.blast import NCBIBlastConnector
from bioagent.databases.ncbi.ddbj import DDBJConnector
from bioagent.databases.ncbi.ena import ENAConnector
from bioagent.databases.ncbi.gene import NCBIGeneConnector
from bioagent.databases.ncbi.genbank import GenBankConnector
from bioagent.databases.ncbi.protein import NCBIProteinConnector
from bioagent.databases.ncbi.refseq import RefSeqConnector
from bioagent.databases.ncrna.mirbase import MiRBaseConnector
from bioagent.databases.ncrna.noncode import NONCODEConnector
from bioagent.databases.ncrna.rfam import RfamConnector
from bioagent.databases.orthology.eggnog import EggNOGConnector
from bioagent.databases.orthology.oma import OMAConnector
from bioagent.databases.orthology.orthodb import OrthoDBConnector
from bioagent.databases.pathways.brenda import BRENDAConnector
from bioagent.databases.pathways.biocyc import BioCycConnector
from bioagent.databases.pathways.cazy import CAZyConnector
from bioagent.databases.pathways.kegg import KEGGConnector
from bioagent.databases.pathways.merops import MEROPSConnector
from bioagent.databases.pathways.panther import PANTHERConnector
from bioagent.databases.pathways.reactome import ReactomeConnector
from bioagent.databases.structure.cath import CATHConnector
from bioagent.databases.structure.pdb import PDBConnector
from bioagent.databases.structure.scop import SCOPConnector
from bioagent.databases.structure.superfamily import SuperfamilyConnector
from bioagent.databases.uniprot.client import UniProtConnector


def build_connectors(settings):
    return [
        NCBIGeneConnector(settings),
        GenBankConnector(settings),
        RefSeqConnector(settings),
        ENAConnector(settings),
        DDBJConnector(settings),
        NCBIProteinConnector(settings),
        NCBIBlastConnector(settings),
        GEOConnector(settings),
        UniProtConnector(settings),
        EnsemblConnector(settings),
        EnsemblGenomesConnector(settings),
        PfamConnector(settings),
        CDDConnector(settings),
        PROSITEConnector(settings),
        SMARTConnector(settings),
        TIGRFAMsConnector(settings),
        PDBConnector(settings),
        CATHConnector(settings),
        SCOPConnector(settings),
        SuperfamilyConnector(settings),
        RfamConnector(settings),
        KEGGConnector(settings),
        ReactomeConnector(settings),
        BioCycConnector(settings),
        BRENDAConnector(settings),
        CAZyConnector(settings),
        MEROPSConnector(settings),
        EggNOGConnector(settings),
        OrthoDBConnector(settings),
        OMAConnector(settings),
        BioGRIDConnector(settings),
        STRINGConnector(settings),
        PANTHERConnector(settings),
        ArrayExpressConnector(settings),
        NONCODEConnector(settings),
        MiRBaseConnector(settings),
        UCSCConnector(settings),
    ]
