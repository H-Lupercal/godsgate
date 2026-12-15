# Biology toolbox | discovery inventory

242 entries, including models, datasets, desktop software, online services and APIs. A single provider can have separate entries for its app and its API. This is a shortlist for development, not an exhaustive registry or an installation manifest.

## Reading the directory

- **Local candidate**: consider an optional local install or launcher. This does not certify offline operation, license, model access or hardware compatibility.
- **API candidate**: consider a connector. A **JSON** link means one unauthenticated read returned HTTP 200 and JSON in this survey, not that a connector exists. All other endpoints are untested unless noted.
- **Open site**: use the existing site or documentation. No file is sent by this directory.
- **AI resource** includes pretrained outputs and data collections. **Companion** covers conventional tools, viewers and references. Categories reflect the proposed use, not every feature.
- Source checks on 2026-12-14 used public HTTP requests. Pages can require JavaScript. Blocked, empty or timed-out pages are unverified leads, not evidence a service is down. Account requirements, fees and licenses need individual review. Europe PMC timed out on the example search. No private files or keys were submitted.

## Suggested first workflows

1. **Field notes:** match a plant name in GBIF and iNaturalist. Offer plant photo identification separately, only after explaining that the photo goes to Pl@ntNet.
2. **Microscopy:** explore an optional local Cellpose runner; link to napari for viewing results.
3. **Reference lookup:** display a UniProt record beside an existing AlphaFold DB prediction. Distinguish predictions from experimental structures.

## Microscopy & images

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [BiaPy](https://github.com/BiaPyX/BiaPy) [12] | Run deep learning workflows on biological images | AI | Local candidate | Page returned |
| [BioImage Model Zoo](https://bioimage.io/) [16] | Find pretrained microscopy models | AI resource | Open site | Page returned |
| [CARE](https://github.com/CSBDeep/CSBDeep) [6] | Restore noisy microscopy images | AI | Local candidate | Page returned |
| [Cellpose](https://github.com/MouseLand/cellpose) [1] | Outline individual cells in a microscopy image | AI | Local candidate | Page returned |
| [CellProfiler](https://cellprofiler.org/) [19] | Measure cells across many images | Companion | Local candidate | Page returned |
| [CellProfiler Analyst](https://cellprofileranalyst.org/) [8] | Classify cell phenotypes interactively | AI | Local candidate | Page returned |
| [DeepCell](https://github.com/vanvalenlab/deepcell-tf) [4] | Segment cells in tissue images | AI | Local candidate | Page returned |
| [Fiji](https://imagej.net/software/fiji/) [20] | Inspect and process scientific images | Companion | Local candidate | Page returned |
| [Fiji Trainable Weka](https://imagej.net/plugins/tws/) [10] | Label pixels with a trainable classifier | AI | Local candidate | Page returned |
| [ilastik](https://www.ilastik.org/) [3] | Teach a pixel classifier by painting examples | AI | Local candidate | Page returned |
| [Image Data Resource](https://idr.openmicroscopy.org/) [17] | Find example microscopy datasets | Companion | Open site | Page returned |
| [Labkit](https://imagej.net/plugins/labkit/) [11] | Annotate and segment large image stacks | AI | Local candidate | Page returned |
| [micro-sam](https://github.com/computational-cell-analytics/micro-sam) [5] | Correct microscope segmentation with clicks | AI | Local candidate | Page returned |
| [napari](https://napari.org/) [18] | Inspect multidimensional images and overlays | Companion | Local candidate | Page returned |
| [Noise2Void](https://github.com/juglab/n2v) [7] | Denoise images without clean reference pairs | AI | Local candidate | Page returned |
| [QuPath](https://qupath.github.io/) [9] | Annotate and classify whole-slide tissue images | AI | Local candidate | Page returned |
| [StarDist](https://github.com/stardist/stardist) [2] | Separate crowded, roughly round nuclei | AI | Local candidate | Page returned |
| [Trackastra](https://github.com/weigertlab/trackastra) [14] | Track cells in time-lapse images | AI | Local candidate | Page returned |
| [U-Segment3D](https://github.com/DanuserLab/u-segment3D) [15] | Combine 2D segmentations into 3D cell masks | Companion | Local candidate | Page returned |
| [ZeroCostDL4Mic](https://github.com/HenriquesLab/ZeroCostDL4Mic) [13] | Explore notebook-based microscopy models | AI | Open site | Page returned |

## Field biology & behavior

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [BeeMachine](https://beemachine.ai/) [37] | Get bee identification suggestions | AI | Open site | Page returned |
| [BirdNET Analyzer](https://github.com/birdnet-team/BirdNET-Analyzer) [26] | Find bird calls in recordings | AI | Local candidate | Page returned |
| [Calflora](https://www.calflora.org/) [44] | Explore California plant records | Companion | Open site | Page returned |
| [DeepLabCut](https://www.deeplabcut.org/) [30] | Track animal body landmarks in video | AI | Local candidate | Page returned |
| [eBird](https://ebird.org/) [43] | Explore bird observations and distribution maps | Companion | Open site | Blocked or challenged |
| [GBIF](https://techdocs.gbif.org/en/openapi/) [39] | Match taxon names and find occurrence records | Companion | API candidate · [JSON](https://api.gbif.org/v1/species/match?name=Dudleya) | Page returned |
| [iNaturalist](https://www.inaturalist.org/) [23] | Get species suggestions and community review | AI | Open site | Page returned |
| [iNaturalist API](https://api.inaturalist.org/v1/docs/) [40] | Search taxa and public observations | Companion | API candidate · [JSON](https://api.inaturalist.org/v1/taxa?q=Dudleya&per_page=1) | Page returned |
| [Jepson eFlora](https://ucjeps.berkeley.edu/eflora/) [45] | Identify California plants using botanical keys | Companion | Open site | Page returned |
| [Keypoint-MoSeq](https://github.com/dattalab/keypoint-moseq) [33] | Discover recurring movements from keypoints | AI | Local candidate | Page returned |
| [Koogu](https://github.com/shyamblast/Koogu) [29] | Classify animal sounds | AI | Local candidate | Page returned |
| [MegaDetector](https://github.com/agentmorris/MegaDetector) [34] | Find animals in camera-trap images | AI | Local candidate | Page returned |
| [Merlin Bird ID](https://merlin.allaboutbirds.org/) [25] | Recognize birds by sight or sound | AI | Open site | Blocked or challenged |
| [OpenSoundscape](https://opensoundscape.org/) [28] | Detect calls in long audio recordings | AI | Local candidate | Page returned |
| [Perch](https://github.com/google-research/perch) [27] | Compare wildlife sounds using audio embeddings | AI | Local candidate | Page returned |
| [Pl@ntNet API](https://my.plantnet.org/) [22] | Request plant ID suggestions from photos; requires a provider key | AI | API candidate | Page returned |
| [Pl@ntNet Identify](https://identify.plantnet.org/) [21] | Identify a plant from photos | AI | Open site | Blocked or challenged |
| [PlantCV](https://plantcv.org/) [38] | Measure plant traits from photographs | Companion | Local candidate | Page returned |
| [Plants of the World Online](https://powo.science.kew.org/) [41] | Check accepted plant names and distributions | Companion | Open site | Blocked or challenged |
| [Seek](https://www.inaturalist.org/pages/seek_app) [24] | Identify organisms with a phone camera | AI | Open site | Blocked or challenged |
| [SimBA](https://github.com/sgoldenlab/simba) [32] | Classify behavior from pose tracks | AI | Local candidate | Page returned |
| [SLEAP](https://sleap.ai/) [31] | Track multiple animal poses | AI | Local candidate | Page returned |
| [SpeciesNet](https://github.com/google/cameratrapai) [35] | Identify wildlife in camera-trap photographs | AI | Local candidate | Page returned |
| [Wildlife Insights](https://www.wildlifeinsights.org/) [36] | Review camera-trap photos with automated labels | AI | Open site | Page returned |
| [World Flora Online](https://www.worldfloraonline.org/) [42] | Explore plant taxonomy | Companion | Open site | Page returned |

## Cell atlases & expression

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [Broad Single Cell Portal](https://singlecell.broadinstitute.org/single_cell) [71] | Explore published single-cell studies | Companion | Open site | Page returned |
| [Cell2location](https://github.com/BayraktarLab/cell2location) [53] | Map cell types onto tissue sections | AI | Local candidate | Page returned |
| [CellAssign](https://github.com/Irrationone/cellassign) [61] | Assign cells with marker gene information | Companion | Local candidate | Page returned |
| [CellBender](https://github.com/broadinstitute/CellBender) [55] | Estimate background noise in count matrices | AI | Local candidate | Page returned |
| [CellTypist](https://www.celltypist.org/) [46] | Suggest cell types from gene expression | AI | Local candidate | Page returned |
| [CELLxGENE Discover](https://cellxgene.cziscience.com/) [65] | Browse public single-cell atlases | Companion | Open site | Page returned |
| [EBI Expression Atlas](https://www.ebi.ac.uk/gxa/home) [68] | Look up expression across studies | Companion | Open site | Blocked or challenged |
| [Geneformer](https://huggingface.co/ctheodoris/Geneformer) [52] | Explore a pretrained gene expression model | AI | Local candidate | Page returned |
| [GTEx Portal](https://gtexportal.org/home/) [70] | Compare expression across human tissues | Companion | Open site | Page returned |
| [Human Cell Atlas](https://www.humancellatlas.org/) [66] | Find reference cell datasets | Companion | Open site | Page returned |
| [Human Protein Atlas](https://www.proteinatlas.org/) [67] | Inspect tissue and cell expression images | Companion | Open site | Page returned |
| [NCBI GEO](https://www.ncbi.nlm.nih.gov/geo/) [69] | Find published expression datasets | Companion | Open site | Blocked or challenged |
| [Scanpy](https://scanpy.readthedocs.io/) [62] | Explore and visualize single-cell expression | Companion | Local candidate | Page returned |
| [scANVI](https://docs.scvi-tools.org/en/stable/user_guide/models/scanvi.html) [48] | Transfer cell labels from a reference | AI | Local candidate | Page returned |
| [scArches](https://github.com/theislab/scarches) [50] | Map cells into an existing atlas | AI | Local candidate | Page returned |
| [scFoundation](https://github.com/biomap-research/scFoundation) [57] | Explore cell embeddings from expression data | AI | Local candidate | Page returned |
| [scGPT](https://github.com/bowang-lab/scGPT) [51] | Explore pretrained single-cell representations | AI | Local candidate | Page returned |
| [scPRINT](https://github.com/cantinilab/scPRINT) [58] | Explore pretrained cell and gene embeddings | AI | Local candidate | Page returned |
| [scvi-tools](https://scvi-tools.org/) [47] | Explore latent representations of single-cell data | AI | Local candidate | Page returned |
| [Seurat](https://satijalab.org/seurat/) [63] | Analyze single-cell datasets in R | Companion | Local candidate | Page returned |
| [SOLO](https://docs.scvi-tools.org/en/stable/user_guide/models/solo.html) [56] | Flag likely doublets in single-cell data | AI | Local candidate | Page returned |
| [SpaGCN](https://github.com/jianhuupenn/SpaGCN) [60] | Find tissue regions from expression and images | AI | Local candidate | Page returned |
| [Squidpy](https://squidpy.readthedocs.io/) [64] | Explore spatial cell neighborhoods | Companion | Local candidate | Page returned |
| [STAGATE](https://github.com/QIFEIDKN/STAGATE) [59] | Identify spatial domains in tissue data | AI | Local candidate | Page returned |
| [Tangram](https://github.com/broadinstitute/Tangram) [54] | Align single-cell measurements to spatial data | AI | Local candidate | Page returned |
| [totalVI](https://docs.scvi-tools.org/en/stable/user_guide/models/totalvi.html) [49] | Explore paired RNA and protein measurements | AI | Local candidate | Page returned |

## Protein & structure viewers

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [AlphaFold DB](https://alphafold.ebi.ac.uk/api-docs) [72] | Retrieve existing AI structure predictions by accession | AI resource | API candidate · [JSON](https://alphafold.ebi.ac.uk/api/prediction/P69905) | Page returned |
| [CATH](https://www.cathdb.info/) [84] | Explore structural domain classifications | Companion | Open site | Page returned |
| [ChimeraX](https://www.cgl.ucsf.edu/chimerax/) [80] | Inspect molecular structures on desktop | Companion | Local candidate | Page returned |
| [ESM Metagenomic Atlas](https://esmatlas.com/atlas) [164] | Browse previously predicted structures | AI resource | Open site | Page returned |
| [iCn3D](https://www.ncbi.nlm.nih.gov/Structure/icn3d/) [82] | Inspect and share 3D views | Companion | Open site | Page returned |
| [InterPro](https://www.ebi.ac.uk/interpro/) [83] | Read protein family descriptions | Companion | Open site | Page returned |
| [ModelArchive](https://www.modelarchive.org/) [74] | Find deposited computational models | Companion | Open site | Page returned |
| [Mol*](https://molstar.org/) [79] | View a 3D structure interactively | Companion | Open site | Page returned |
| [PDBe](https://www.ebi.ac.uk/pdbe/) [78] | Explore deposited structures and annotations | Companion | Open site | Page returned |
| [Proteopedia](https://proteopedia.org/) [85] | Learn from interactive structure explanations | Companion | Open site | Blocked or challenged |
| [PyMOL](https://pymol.org/) [81] | Render molecular figures | Companion | Local candidate | Page returned |
| [RCSB Data API](https://data.rcsb.org/) [76] | Read metadata for a known PDB ID | Companion | API candidate · [JSON](https://data.rcsb.org/rest/v1/core/entry/4HHB) | Page returned |
| [RCSB PDB](https://www.rcsb.org/) [75] | Explore experimental molecular structures | Companion | Open site | Page returned |
| [UniProt](https://www.uniprot.org/help/api) [77] | Read a protein annotation by accession | Companion | API candidate · [JSON](https://rest.uniprot.org/uniprotkb/P69905.json) | Page returned |

## Genomes, plants & pathways

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [Cytoscape](https://cytoscape.org/) [101] | Visualize biological networks | Companion | Local candidate | Page returned |
| [Dendroscope 3](https://github.com/husonlab/dendroscope3) [165] | View phylogenetic trees and networks | Companion | Local candidate | Page returned |
| [Enrichr](https://maayanlab.cloud/Enrichr/) [103] | Explore gene set enrichment | Companion | Open site | Page returned |
| [Ensembl (Plants redirect)](https://plants.ensembl.org/) [88] | Browse genome records; former Plants link redirects to main site | Companion | Open site | Page returned |
| [Ensembl REST](https://rest.ensembl.org/) [87] | Look up public gene metadata | Companion | API candidate | Page returned |
| [FigTree](https://github.com/rambaut/figtree) [106] | Render a phylogenetic tree | Companion | Local candidate | Page returned |
| [g:Profiler](https://biit.cs.ut.ee/gprofiler/) [102] | Interpret a gene list using annotations | Companion | Open site | Page returned |
| [Gene Ontology](https://geneontology.org/) [99] | Find standard terms for gene functions | Companion | Open site | Page returned |
| [Gramene](https://www.gramene.org/) [94] | Explore comparative plant data | Companion | Open site | Page returned |
| [IGV](https://igv.org/) [90] | View genomic tracks on desktop | Companion | Local candidate | Page returned |
| [iTOL](https://itol.embl.de/) [104] | Annotate an existing evolutionary tree | Companion | Open site | Page returned |
| [JBrowse 2](https://jbrowse.org/jb2/) [91] | Visualize genome annotations | Companion | Local candidate | Page returned |
| [NCBI Gene](https://www.ncbi.nlm.nih.gov/gene/) [86] | Find a gene by name and organism | Companion | API candidate | Blocked or challenged |
| [OneZoom](https://www.onezoom.org/) [109] | Explore the tree of life visually | Companion | Open site | Page returned |
| [Open Tree of Life](https://tree.opentreeoflife.org/) [107] | Explore relationships among species | Companion | Open site | Page returned |
| [Phytozome](https://phytozome-next.jgi.doe.gov/) [93] | Explore plant genome collections | Companion | Open site | Page returned |
| [Plant Reactome](https://plantreactome.gramene.org/) [96] | Explore plant pathways | Companion | Open site | Page returned |
| [PLAZA](https://bioinformatics.psb.ugent.be/plaza/) [95] | Browse plant gene families | Companion | Open site | Blocked or challenged |
| [Reactome](https://reactome.org/) [97] | Browse curated pathway diagrams | Companion | Open site | Page returned |
| [STRING](https://string-db.org/) [100] | Explore functional associations between proteins | Companion | Open site | Page returned |
| [TAIR](https://www.arabidopsis.org/) [92] | Read Arabidopsis gene records | Companion | Open site | Blocked or challenged |
| [TimeTree](https://timetree.org/) [108] | Explore published species divergence estimates | Companion | Open site | Page returned |
| [UCSC Genome Browser](https://genome.ucsc.edu/) [89] | Inspect genome annotation tracks | Companion | Open site | Page returned |
| [WikiPathways](https://www.wikipathways.org/) [98] | Explore community pathway maps | Companion | Open site | Page returned |

## Literature & scientific text

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [BioBERT](https://github.com/dmis-lab/biobert) [122] | Process biomedical abstracts with a language model | AI | Local candidate | Page returned |
| [bioRxiv](https://api.biorxiv.org/) [136] | Find biology preprints and publication links | Companion | API candidate | Page returned |
| [Connected Papers](https://www.connectedpapers.com/) [129] | View a graph of related studies | Companion | Open site | Page returned |
| [Consensus](https://consensus.app/) [111] | Search research questions and inspect source papers | AI | Open site | Page returned |
| [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) [134] | Resolve DOI metadata | Companion | API candidate · [JSON](https://api.crossref.org/works/10.1038/s41586-021-03819-2) | Page returned |
| [Docling](https://github.com/docling-project/docling) [127] | Parse tables and text from scientific PDFs | AI | Local candidate | Page returned |
| [Elicit](https://elicit.com/) [110] | Extract study details from publications | AI | Open site | Page returned |
| [Europe PMC](https://europepmc.org/RestfulWebService) [131] | Search life science literature and abstracts | Companion | API candidate | Blocked or challenged |
| [Explainpaper](https://www.explainpaper.com/) [116] | Explain selected passages in a paper | AI | Open site | Page returned |
| [Google Notebook (NotebookLM)](https://notebooklm.google.com/) [128] | Ask questions across selected sources | AI | Open site | Page returned |
| [GROBID](https://github.com/kermitt2/grobid) [125] | Extract structured text and references from PDFs | AI | Local candidate | Page returned |
| [MedCPT](https://github.com/ncbi/MedCPT) [123] | Search biomedical papers by semantic similarity | AI | Local candidate | Page returned |
| [Open Knowledge Maps](https://openknowledgemaps.org/) [118] | Cluster papers on a topic visually | AI | Open site | Page returned |
| [OpenAlex](https://developers.openalex.org/) [133] | Find scholarly metadata; developer link redirects to Help | Companion | API candidate | Page returned |
| [PaperQA2](https://github.com/Future-House/paper-qa) [126] | Ask cited questions about papers; model provider may be remote | AI | Open site | Page returned |
| [PubMed / E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25501/) [132] | Search PubMed records and retrieve citations | Companion | API candidate | Blocked or challenged |
| [PubMedBERT / BiomedBERT](https://huggingface.co/microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext) [121] | Use pretrained biomedical text representations | AI | Local candidate | Page returned |
| [PubTator 3](https://www.ncbi.nlm.nih.gov/research/pubtator3/) [119] | Explore named biomedical concepts in papers | AI | Open site | Page returned |
| [ResearchRabbit](https://www.researchrabbit.ai/) [130] | Explore connected authors and papers | Companion | Open site | Page returned |
| [Scholarcy](https://www.scholarcy.com/) [115] | Break papers into structured reading notes | AI | Open site | Blocked or challenged |
| [SciSpace](https://scispace.com/) [114] | Ask questions about a paper | AI | Open site | Blocked or challenged |
| [scispaCy](https://allenai.github.io/scispacy/) [120] | Recognize biomedical terms locally | AI | Local candidate | Page returned |
| [scite](https://scite.ai/) [113] | Read citations in context | AI | Open site | Blocked or challenged |
| [Semantic Scholar](https://www.semanticscholar.org/) [112] | Find related papers and summaries | AI | Open site | Page returned |
| [SPECTER2](https://github.com/allenai/SPECTER2) [124] | Compare papers using document embeddings | AI | Local candidate | Page returned |
| [Undermind](https://www.undermind.ai/) [117] | Explore literature on a focused question | AI | Open site | Page returned |
| [Unpaywall](https://unpaywall.org/products/api) [135] | Find open versions of papers by DOI | Companion | API candidate | Page returned |
| [Zotero](https://www.zotero.org/) [137] | Organize references and PDFs locally | Companion | Local candidate | Page returned |

## Neuroscience & imaging

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [3D Slicer](https://www.slicer.org/) [149] | View and annotate medical image volumes | Companion | Local candidate | Page returned |
| [Allen Brain Atlas](https://portal.brain-map.org/) [150] | Browse brain reference atlases | Companion | Open site | Page returned |
| [CaImAn](https://github.com/flatironinstitute/CaImAn) [139] | Analyze calcium and voltage recordings | Companion | Local candidate | Page returned |
| [FastSurfer](https://github.com/Deep-MI/FastSurfer) [144] | Segment brain MRI scans | AI | Local candidate | Page returned |
| [Kilosort](https://github.com/MouseLand/Kilosort) [140] | Sort spikes in extracellular recordings | Companion | Local candidate | Page returned |
| [MedSAM](https://github.com/bowang-lab/MedSAM) [146] | Outline regions in research medical images | AI | Local candidate | Page returned |
| [MONAI](https://github.com/Project-MONAI/MONAI) [167] | Work with medical image AI models | AI | Local candidate | Page returned |
| [nnU-Net](https://github.com/MIC-DKFZ/nnUNet) [141] | Segment biomedical image volumes | AI | Local candidate | Page returned |
| [OpenNeuro](https://openneuro.org/) [151] | Find public neuroscience datasets | Companion | Open site | Page returned |
| [Suite2p](https://github.com/MouseLand/suite2p) [138] | Find active regions in calcium imaging | Companion | Local candidate | Page returned |
| [SynthSeg](https://github.com/BBillot/SynthSeg) [145] | Label brain regions across MRI contrasts | AI | Local candidate | Page returned |
| [TIAToolbox](https://github.com/TissueImageAnalytics/tiatoolbox) [147] | Explore computational pathology slides | AI | Local candidate | Page returned |
| [TotalSegmentator](https://github.com/wasserth/TotalSegmentator) [143] | Label anatomy in research CT and MRI images | AI | Local candidate | Page returned |
| [UNI](https://github.com/mahmoodlab/UNI) [148] | Extract representations of pathology images | AI | Local candidate | Page returned |

## Workspaces & tool discovery

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [bio.tools](https://bio.tools/) [153] | Find tools by scientific task or data type | Companion | Open site | Page returned |
| [Bioconda](https://bioconda.github.io/) [156] | Find installable bioinformatics packages | Companion | Open site | Page returned |
| [Bioconductor](https://bioconductor.org/) [155] | Browse analysis packages for R | Companion | Open site | Page returned |
| [BioContainers](https://biocontainers.pro/) [154] | Look for packaged bioinformatics tools | Companion | Open site | Page returned |
| [Galaxy](https://usegalaxy.org/) [152] | Use a hosted bioinformatics workspace | Companion | Open site | Page returned |
| [Galaxy Training Network](https://training.galaxyproject.org/) [158] | Find guided bioinformatics lessons | Companion | Open site | Page returned |
| [JupyterLab](https://jupyter.org/) [161] | Open local research notebooks | Companion | Local candidate | Page returned |
| [KNIME](https://www.knime.com/) [160] | Explore tabular datasets with a visual workflow | Companion | Local candidate | Page returned |
| [Morpheus](https://software.broadinstitute.org/morpheus/) [162] | Explore a matrix as a heatmap | Companion | Open site | Page returned |
| [MultiQC](https://multiqc.info/) [163] | Combine quality reports in one view | Companion | Local candidate | Page returned |
| [Orange Data Mining](https://orangedatamining.com/) [159] | Build visual data analysis workflows | Companion | Local candidate | Page returned |
| [WorkflowHub](https://workflowhub.eu/) [157] | Explore shared scientific workflows | Companion | Open site | Timeout |

## Plant phenotyping & biodiversity models

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [BatDetect2](https://github.com/macaodha/batdetect2) [179] | Identify bat calls in ultrasonic recordings | AI | Local candidate | Page returned |
| [BioCLIP](https://github.com/Imageomics/bioclip) [168] | Compare biological images and species names | AI | Local candidate | Page returned |
| [BioCLIP 2](https://github.com/Imageomics/bioclip-2) [169] | Explore biological image features across scales | AI | Local candidate | Page returned |
| [Biodiversity Heritage Library](https://www.biodiversitylibrary.org/) [188] | Read historical field guides and taxonomic works | Companion | Open site | Blocked or challenged |
| [BirdSet](https://github.com/DBD-research-group/BirdSet) [178] | Compare bird audio classification models | AI resource | Local candidate | Page returned |
| [Catalogue of Life](https://www.catalogueoflife.org/) [190] | Check species classification and synonyms | Companion | Open site | Page returned |
| [CCH2](https://cch2.org/portal/) [187] | Find California herbarium specimens | Companion | Open site | Blocked or challenged |
| [DeepEthogram](https://github.com/jbohnslav/deepethogram) [184] | Label behaviors directly from video | AI | Local candidate | Page returned |
| [DeepFaune](https://www.deepfaune.cnrs.fr/) [177] | Classify European wildlife photos | AI | Local candidate | Page returned |
| [DeepForest](https://github.com/weecology/DeepForest) [172] | Detect tree crowns in aerial photographs | AI | Local candidate | Page returned |
| [DeepLabCut-Live](https://github.com/DeepLabCut/DeepLabCut-live) [176] | Track posture in incoming video frames | AI | Local candidate | Page returned |
| [Global Biotic Interactions](https://www.globalbioticinteractions.org/) [191] | Find observations of ecological interactions | Companion | Open site | Page returned |
| [idtracker.ai](https://idtracker.ai/) [212] | Track individual animals in a group | AI | Local candidate | Page returned |
| [ImageJ](https://imagej.net/ij/) [185] | Measure area and color in specimen photos | Companion | Local candidate | Page returned |
| [LeafMachine3](https://github.com/Gene-Weaver/LeafMachine3) [211] | Measure leaf traits on herbarium sheets | AI | Local candidate | Page returned |
| [Lightning Pose](https://github.com/danbider/lightning-pose) [181] | Estimate animal poses with uncertainty | AI | Local candidate | Page returned |
| [OBIS](https://obis.org/) [189] | Explore marine biodiversity observations | Companion | Open site | Page returned |
| [Open Tree Taxonomy](https://tree.opentreeoflife.org/taxonomy/browse) [192] | Explore standardized taxon names | Companion | Open site | Empty page |
| [PanSeg / PlantSeg](https://github.com/hci-unihd/plant-seg) [174] | Segment cells in volumetric microscopy | AI | Local candidate | Page returned |
| [PlantDoc](https://github.com/pratikkayal/PlantDoc-Dataset) [175] | Explore labeled photographs of plant leaves | AI resource | Open site | Page returned |
| [QGIS](https://qgis.org/) [186] | Plot field observations on maps | Companion | Local candidate | Page returned |
| [RootPainter](https://github.com/Abe404/root_painter) [171] | Segment roots with interactive annotations | AI | Local candidate | Page returned |
| [TreeLearn](https://github.com/ecker-lab/TreeLearn) [173] | Separate individual trees in forest point clouds | AI | Local candidate | Page returned |
| [TRex](https://github.com/mooch443/trex) [183] | Follow groups of moving animals in video | AI | Local candidate | Page returned |
| [WhisperSeg](https://github.com/nianlonggu/WhisperSeg) [180] | Segment animal vocalizations in audio | AI | Local candidate | Page returned |

## Research assistants & reference AI

| Tool and source | What to try | Kind | Suggested access | Source check |
|---|---|---|---|---|
| [AnythingLLM](https://anythingllm.com/) [203] | Explore documents with a configurable model | AI | Local candidate | Page returned |
| [ASReview](https://github.com/asreview/asreview) [213] | Prioritize abstracts during systematic screening | AI | Local candidate | Page returned |
| [BioLORD](https://huggingface.co/FremyCompany/BioLORD-2023) [204] | Compare biomedical concept names and definitions | AI | Local candidate | Page returned |
| [BiomedCLIP](https://huggingface.co/microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224) [206] | Search biomedical figures by description | AI | Local candidate | Page returned |
| [BioViL-T](https://huggingface.co/microsoft/BiomedVLP-BioViL-T) [207] | Study image and text representations in radiology | AI | Local candidate | Page returned |
| [ChatPDF](https://www.chatpdf.com/) [194] | Ask questions about a PDF | AI | Open site | Page returned |
| [Claude for Life Sciences](https://www.anthropic.com/news/claude-for-life-sciences) [193] | Read about Claude integrations for life sciences | AI | Open site | Page returned |
| [Litmaps](https://www.litmaps.com/) [197] | Discover papers through citation relationships | Companion | Open site | Page returned |
| [LM Studio](https://lmstudio.ai/) [201] | Manage local language models and chat offline | AI | Local candidate | Page returned |
| [Marker](https://github.com/datalab-to/marker) [209] | Convert research PDFs into structured text | AI | Local candidate | Page returned |
| [MinerU](https://github.com/opendatalab/MinerU) [210] | Extract tables and formulas from PDFs | AI | Local candidate | Page returned |
| [Ollama](https://ollama.com/) [200] | Host compatible language models locally | AI | Local candidate | Page returned |
| [Open WebUI](https://github.com/open-webui/open-webui) [202] | Use a local chat interface with selected providers | AI | Local candidate | Page returned |
| [OpenCLIP](https://github.com/mlfoundations/open_clip) [208] | Explore image-text embeddings locally | AI | Local candidate | Page returned |
| [Paper Digest](https://www.paperdigest.org/) [195] | Browse research summaries | AI | Open site | Page returned |
| [PubMedCLIP](https://github.com/sarahESL/PubMedCLIP) [214] | Compare medical images and captions | AI | Local candidate | Page returned |
| [Rayyan](https://www.rayyan.ai/) [199] | Screen papers for literature reviews | AI | Open site | Page returned |
| [SciSummary](https://scisummary.com/) [196] | Summarize scientific articles | AI | Open site | Page returned |

## Provider additions

External links only. Provider labels include hosts and partners, not necessarily authors. Account requirements and usage fees can change.

| Provider | Resource | Purpose | Kind |
| --- | --- | --- | --- |
| Biohub | [ESM3](https://biohub.ai/models/esm3) | Multimodal protein model overview | AI |
| Biohub | [ESM Cambrian (ESMC)](https://biohub.ai/models/esmc) | Protein language model overview | AI |
| Biohub | [ESMFold2](https://biohub.ai/models/esmfold2) | Protein structure prediction model overview | AI |
| Biohub | [Cytoland](https://biohub.org/life-science/virtual-staining-for-real-cells/) | Explore virtual staining of microscopy images | AI |
| Biohub | [VariantFormer](https://virtualcellmodels.cziscience.com/model/variantformer) | Explore tissue-specific gene expression predictions | AI |
| Biohub | [Virtual Cell Models](https://virtualcellmodels.cziscience.com/models) | Browse the Virtual Cells Platform model directory | AI resource |
| Biohub | [AI Workspace](https://virtualcellmodels.cziscience.com/ai-workspace) | Explore hosted single-cell analysis workspaces | AI |
| Biohub | [Biohub Benchmarks](https://virtualcellmodels.cziscience.com/benchmarks) | Compare evaluation results across models | AI resource |
| Biohub | [CELLxGENE Census](https://chanzuckerberg.github.io/cellxgene-census/) | Read documentation for the single-cell census | Companion |
| Biohub | [CryoET Data Portal](https://cryoetdataportal.czscience.com/) | Explore cryo-electron tomography datasets | Companion |
| Biohub | [Tabula Sapiens](https://tabula-sapiens-portal.ds.czbiohub.org/) | Explore a human multi-organ cell atlas | Companion |
| Biohub | [OpenCell](https://opencell.czbiohub.org/) | Explore human protein localization and interactions | Companion |
| Biohub | [ZebraHub](https://zebrahub.ds.czbiohub.org/) | Browse a zebrafish developmental atlas | Companion |
| Biohub | [SubCell](https://virtualcellmodels.cziscience.com/model/0193323e-ebd5-727c-bb32-87ed8f737213) | Explore models of cellular images and protein localization | AI |
| Biohub | [VisCy](https://github.com/mehta-lab/viscy) | Explore single-cell image phenotyping software | AI |
| Biohub | [WaveOrder](https://virtualcellmodels.cziscience.com/model/waveorder) | Explore computational microscopy reconstruction | Companion |
| Biohub | [Biohub Datasets](https://virtualcellmodels.cziscience.com/datasets) | Find standardized datasets for virtual cells | AI resource |
| Biohub | [Organelle Box](https://organelles.czbiohub.org/) | Explore cellular organelle images | Companion |
| Biohub | [Tabula Muris Senis](https://tabula-muris-senis.ds.czbiohub.org/) | Browse mouse cells across ages | Companion |
| Biohub | [Human Lung Cell Atlas](https://hlca.ds.czbiohub.org/) | Browse lung cell reference data | Companion |
| Biohub | [Aydin](https://royerlab.github.io/aydin/) | Explore self-supervised image denoising | AI |
| Biohub | [cytoself](https://github.com/royerlab/cytoself) | Explore representations of protein localization images | AI |
| Biohub | [shrimPy](https://github.com/czbiohub-sf/shrimPy) | Read about correlative microscopy software | Companion |
| Biohub | [dexp](https://github.com/royerlab/dexp) | Explore light-sheet microscopy visualization | Companion |
| Biohub | [Biohub Platforms](https://biohub.org/platforms/) | Browse the scientific resources directory | Companion |
| Biohub | [Biohub AI Models](https://biohub.org/ai-models/) | Explore model documentation and research | AI resource |
| Google DeepMind | [AlphaFold research](https://deepmind.google/science/alphafold/) | Read the AlphaFold project overview | AI resource |
| Arc Institute | [Arc Virtual Cell Atlas](https://arcinstitute.org/tools/virtualcellatlas) | Explore Arc single-cell datasets | AI resource |
| Arc Institute | [Virtual Cell Challenge](https://virtualcellchallenge.org/) | Browse cell model benchmarks and results | AI resource |
| NVIDIA BioNeMo | [BioNeMo documentation](https://docs.nvidia.com/bionemo-framework/latest/) | Browse the BioNeMo framework documentation | AI resource |
| NVIDIA BioNeMo | [BioNeMo platform](https://www.nvidia.com/en-us/clara/bionemo/) | Compare framework and hosted service options | AI resource |
| Allen Institute | [Allen Brain Cell Atlas](https://portal.brain-map.org/atlases-and-data/bkp/abc-atlas) | Explore cell types and spatial brain maps | Companion |
| Hugging Face | [Hugging Face Hub](https://huggingface.co/docs/hub/index) | Read about model cards, datasets and access controls | AI resource |
| NCBI | [NCBI Datasets](https://www.ncbi.nlm.nih.gov/datasets/) | Browse public datasets and documentation | Companion |
| EMBL-EBI | [EMBL-EBI Services](https://www.ebi.ac.uk/services/) | Browse data resources and training | Companion |
| Broad Institute | [Broad Data Sciences](https://www.broadinstitute.org/data-sciences-platform) | Explore data science projects and resources | Companion |

## Sources

[1] https://github.com/MouseLand/cellpose
[2] https://github.com/stardist/stardist
[3] https://www.ilastik.org
[4] https://github.com/vanvalenlab/deepcell-tf
[5] https://github.com/computational-cell-analytics/micro-sam
[6] https://github.com/CSBDeep/CSBDeep
[7] https://github.com/juglab/n2v
[8] https://cellprofileranalyst.org
[9] https://qupath.github.io
[10] https://imagej.net/plugins/tws
[11] https://imagej.net/plugins/labkit
[12] https://github.com/BiaPyX/BiaPy
[13] https://github.com/HenriquesLab/ZeroCostDL4Mic
[14] https://github.com/weigertlab/trackastra
[15] https://github.com/DanuserLab/u-segment3D
[16] https://bioimage.io
[17] https://idr.openmicroscopy.org
[18] https://napari.org
[19] https://cellprofiler.org
[20] https://imagej.net/software/fiji
[21] https://identify.plantnet.org
[22] https://my.plantnet.org
[23] https://www.inaturalist.org
[24] https://www.inaturalist.org/pages/seek_app
[25] https://merlin.allaboutbirds.org
[26] https://github.com/birdnet-team/BirdNET-Analyzer
[27] https://github.com/google-research/perch
[28] https://opensoundscape.org
[29] https://github.com/shyamblast/Koogu
[30] https://www.deeplabcut.org
[31] https://sleap.ai
[32] https://github.com/sgoldenlab/simba
[33] https://github.com/dattalab/keypoint-moseq
[34] https://github.com/agentmorris/MegaDetector
[35] https://github.com/google/cameratrapai
[36] https://www.wildlifeinsights.org
[37] https://beemachine.ai
[38] https://plantcv.org
[39] https://techdocs.gbif.org/en/openapi
[40] https://api.inaturalist.org/v1/docs
[41] https://powo.science.kew.org
[42] https://www.worldfloraonline.org
[43] https://ebird.org
[44] https://www.calflora.org
[45] https://ucjeps.berkeley.edu/eflora
[46] https://www.celltypist.org
[47] https://scvi-tools.org
[48] https://docs.scvi-tools.org/en/stable/user_guide/models/scanvi.html
[49] https://docs.scvi-tools.org/en/stable/user_guide/models/totalvi.html
[50] https://github.com/theislab/scarches
[51] https://github.com/bowang-lab/scGPT
[52] https://huggingface.co/ctheodoris/Geneformer
[53] https://github.com/BayraktarLab/cell2location
[54] https://github.com/broadinstitute/Tangram
[55] https://github.com/broadinstitute/CellBender
[56] https://docs.scvi-tools.org/en/stable/user_guide/models/solo.html
[57] https://github.com/biomap-research/scFoundation
[58] https://github.com/cantinilab/scPRINT
[59] https://github.com/QIFEIDKN/STAGATE
[60] https://github.com/jianhuupenn/SpaGCN
[61] https://github.com/Irrationone/cellassign
[62] https://scanpy.readthedocs.io
[63] https://satijalab.org/seurat
[64] https://squidpy.readthedocs.io
[65] https://cellxgene.cziscience.com
[66] https://www.humancellatlas.org
[67] https://www.proteinatlas.org
[68] https://www.ebi.ac.uk/gxa/home
[69] https://www.ncbi.nlm.nih.gov/geo
[70] https://gtexportal.org/home
[71] https://singlecell.broadinstitute.org/single_cell
[72] https://alphafold.ebi.ac.uk/api-docs
[74] https://www.modelarchive.org
[75] https://www.rcsb.org
[76] https://data.rcsb.org
[77] https://www.uniprot.org/help/api
[78] https://www.ebi.ac.uk/pdbe
[79] https://molstar.org
[80] https://www.cgl.ucsf.edu/chimerax
[81] https://pymol.org
[82] https://www.ncbi.nlm.nih.gov/Structure/icn3d
[83] https://www.ebi.ac.uk/interpro
[84] https://www.cathdb.info
[85] https://proteopedia.org
[86] https://www.ncbi.nlm.nih.gov/gene
[87] https://rest.ensembl.org
[88] https://plants.ensembl.org
[89] https://genome.ucsc.edu
[90] https://igv.org
[91] https://jbrowse.org/jb2
[92] https://www.arabidopsis.org
[93] https://phytozome-next.jgi.doe.gov
[94] https://www.gramene.org
[95] https://bioinformatics.psb.ugent.be/plaza
[96] https://plantreactome.gramene.org
[97] https://reactome.org
[98] https://www.wikipathways.org
[99] https://geneontology.org
[100] https://string-db.org
[101] https://cytoscape.org
[102] https://biit.cs.ut.ee/gprofiler
[103] https://maayanlab.cloud/Enrichr
[104] https://itol.embl.de
[106] https://github.com/rambaut/figtree
[107] https://tree.opentreeoflife.org
[108] https://timetree.org
[109] https://www.onezoom.org
[110] https://elicit.com
[111] https://consensus.app
[112] https://www.semanticscholar.org
[113] https://scite.ai
[114] https://scispace.com
[115] https://www.scholarcy.com
[116] https://www.explainpaper.com
[117] https://www.undermind.ai
[118] https://openknowledgemaps.org
[119] https://www.ncbi.nlm.nih.gov/research/pubtator3
[120] https://allenai.github.io/scispacy
[121] https://huggingface.co/microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext
[122] https://github.com/dmis-lab/biobert
[123] https://github.com/ncbi/MedCPT
[124] https://github.com/allenai/SPECTER2
[125] https://github.com/kermitt2/grobid
[126] https://github.com/Future-House/paper-qa
[127] https://github.com/docling-project/docling
[128] https://notebooklm.google.com
[129] https://www.connectedpapers.com
[130] https://www.researchrabbit.ai
[131] https://europepmc.org/RestfulWebService
[132] https://www.ncbi.nlm.nih.gov/books/NBK25501
[133] https://developers.openalex.org
[134] https://www.crossref.org/documentation/retrieve-metadata/rest-api
[135] https://unpaywall.org/products/api
[136] https://api.biorxiv.org
[137] https://www.zotero.org
[138] https://github.com/MouseLand/suite2p
[139] https://github.com/flatironinstitute/CaImAn
[140] https://github.com/MouseLand/Kilosort
[141] https://github.com/MIC-DKFZ/nnUNet
[143] https://github.com/wasserth/TotalSegmentator
[144] https://github.com/Deep-MI/FastSurfer
[145] https://github.com/BBillot/SynthSeg
[146] https://github.com/bowang-lab/MedSAM
[147] https://github.com/TissueImageAnalytics/tiatoolbox
[148] https://github.com/mahmoodlab/UNI
[149] https://www.slicer.org
[150] https://portal.brain-map.org
[151] https://openneuro.org
[152] https://usegalaxy.org
[153] https://bio.tools
[154] https://biocontainers.pro
[155] https://bioconductor.org
[156] https://bioconda.github.io
[157] https://workflowhub.eu
[158] https://training.galaxyproject.org
[159] https://orangedatamining.com
[160] https://www.knime.com
[161] https://jupyter.org
[162] https://software.broadinstitute.org/morpheus
[163] https://multiqc.info
[164] https://esmatlas.com/atlas
[165] https://github.com/husonlab/dendroscope3
[167] https://github.com/Project-MONAI/MONAI
[168] https://github.com/Imageomics/bioclip
[169] https://github.com/Imageomics/bioclip-2
[171] https://github.com/Abe404/root_painter
[172] https://github.com/weecology/DeepForest
[173] https://github.com/ecker-lab/TreeLearn
[174] https://github.com/hci-unihd/plant-seg
[175] https://github.com/pratikkayal/PlantDoc-Dataset
[176] https://github.com/DeepLabCut/DeepLabCut-live
[177] https://www.deepfaune.cnrs.fr
[178] https://github.com/DBD-research-group/BirdSet
[179] https://github.com/macaodha/batdetect2
[180] https://github.com/nianlonggu/WhisperSeg
[181] https://github.com/danbider/lightning-pose
[183] https://github.com/mooch443/trex
[184] https://github.com/jbohnslav/deepethogram
[185] https://imagej.net/ij
[186] https://qgis.org
[187] https://cch2.org/portal
[188] https://www.biodiversitylibrary.org
[189] https://obis.org
[190] https://www.catalogueoflife.org
[191] https://www.globalbioticinteractions.org
[192] https://tree.opentreeoflife.org/taxonomy/browse
[193] https://www.anthropic.com/news/claude-for-life-sciences
[194] https://www.chatpdf.com
[195] https://www.paperdigest.org
[196] https://scisummary.com
[197] https://www.litmaps.com
[199] https://www.rayyan.ai
[200] https://ollama.com
[201] https://lmstudio.ai
[202] https://github.com/open-webui/open-webui
[203] https://anythingllm.com
[204] https://huggingface.co/FremyCompany/BioLORD-2023
[206] https://huggingface.co/microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224
[207] https://huggingface.co/microsoft/BiomedVLP-BioViL-T
[208] https://github.com/mlfoundations/open_clip
[209] https://github.com/datalab-to/marker
[210] https://github.com/opendatalab/MinerU
[211] https://github.com/Gene-Weaver/LeafMachine3
[212] https://idtracker.ai
[213] https://github.com/asreview/asreview
[214] https://github.com/sarahESL/PubMedCLIP
