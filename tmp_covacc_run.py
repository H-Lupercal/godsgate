from __future__ import annotations
import json
import os
import subprocess
import sys
from pathlib import Path
from statistics import mean
from typing import Dict, List
import requests

repo = Path('/home/neil/VSproj/godsgate')
outdir = Path('/home/neil/godsgate_results/covacc')
outdir.mkdir(parents=True, exist_ok=True)
(outdir / 'question.txt').write_text(
    'Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?\n',
    encoding='utf-8',
)

sys.path.insert(0, str(repo))
from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.integrations.ncbi import NCBIClient
from bioagent.models import AlignmentSummary
from bioagent.pipeline.hit_analysis import analyze_hits

settings = Settings.load(str(repo / 'configs/system.toml'))
settings.blast.database_root = str(outdir / 'db')
settings.blast.nr_database = 'corona_accessory_panel'
settings.blast.nt_database = 'corona_accessory_panel_nt'
settings.alignment.enabled = True
settings.alignment.preferred_program = 'mafft'
settings.hermes.enabled = False
settings.retrieval.email = 'test@example.com'
settings.blast.max_target_seqs = 25
settings.blast.parallel_variants = False
Path(settings.blast.database_root).mkdir(parents=True, exist_ok=True)
pipeline = AutonomousBioPipeline(settings)
ncbi = NCBIClient(timeout_seconds=30, email='test@example.com')

def fetch_record(accession: str):
    rec = ncbi.fetch_accession(accession)
    if rec is not None:
        return rec
    text = ''
    try:
        r = requests.get(
            'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi',
            params={'db': 'protein', 'id': accession, 'rettype': 'fasta', 'retmode': 'text', 'email': 'test@example.com'},
            timeout=30,
            headers={'User-Agent': 'Mozilla/5.0'},
        )
        if r.ok:
            text = r.text.strip()
    except Exception:
        text = ''
    if not text:
        proc = subprocess.run(
            ['efetch', '-db', 'protein', '-id', accession, '-format', 'fasta'],
            capture_output=True,
            text=True,
            check=False,
        )
        text = (proc.stdout or '').strip()
    if not text.startswith('>'):
        return None
    header, *seq_lines = text.splitlines()
    seq = ''.join(x.strip() for x in seq_lines if x.strip())
    if not seq:
        return None
    from bioagent.models import SequenceRecord, SequenceType
    return SequenceRecord(
        identifier=accession,
        sequence=seq,
        sequence_type=SequenceType.PROTEIN,
        source='NCBI',
        annotations={'header': header[1:]},
        metadata={'database': 'protein', 'fallback_fetch': True},
    )

panel = [
    ('sars2_orf3a', 'YP_009724391.1'),
    ('sars1_3a', 'NP_828852.2'),
    ('ratg13_ns3', '1802633855'),
    ('sars2_orf8', 'YP_009724396.1'),
    ('ratg13_ns8', '1802633861'),
    ('sars1_orf8a', '1835273135'),
    ('sars1_orf8b', '1835273136'),
    ('mers_orf4a', '510785781'),
    ('mers_orf4b', '510785782'),
]

records = {}
metadata = {}
for label, accession in panel:
    rec = fetch_record(accession)
    if rec is None:
        raise RuntimeError(f'Failed to fetch {accession}')
    rec.identifier = accession
    records[accession] = rec
    metadata[accession] = {
        'label': label,
        'header': rec.annotations.get('header', ''),
        'length': len(rec.sequence),
        'source': rec.source,
    }

(outdir / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')

fasta_path = outdir / 'corona_accessory_panel.faa'
with fasta_path.open('w', encoding='utf-8') as handle:
    for accession, rec in records.items():
        handle.write(f'>{accession} {metadata[accession]["label"]}\n')
        seq = rec.sequence
        for i in range(0, len(seq), 70):
            handle.write(seq[i:i+70] + '\n')

subprocess.run([
    'makeblastdb', '-in', str(fasta_path), '-dbtype', 'prot',
    '-out', str(Path(settings.blast.database_root) / settings.blast.nr_database)
], check=True, capture_output=True, text=True)
os.chdir(settings.blast.database_root)


def parse_fasta_multi(text: str) -> Dict[str, str]:
    seqs: Dict[str, List[str]] = {}
    current = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith('>'):
            current = line[1:].split()[0]
            seqs[current] = []
        else:
            if current is None:
                raise ValueError('FASTA missing header before sequence')
            seqs[current].append(line.strip())
    return {k: ''.join(v) for k, v in seqs.items()}


def alignment_summary_from_fasta(fasta_text: str, query_id: str, compared_ids: List[str]) -> AlignmentSummary:
    aligned = parse_fasta_multi(fasta_text)
    query = aligned[query_id]
    identities = []
    for cid in compared_ids:
        other = aligned[cid]
        matches = 0
        aligned_positions = 0
        for a, b in zip(query, other):
            if a == '-' or b == '-':
                continue
            aligned_positions += 1
            if a == b:
                matches += 1
        identities.append((matches / aligned_positions * 100.0) if aligned_positions else 0.0)
    return AlignmentSummary(
        program='mafft',
        query_identifier=query_id,
        sequence_count=len(aligned),
        aligned_length=len(query),
        mean_identity_to_query=round(mean(identities), 2) if identities else 0.0,
        compared_identifiers=compared_ids,
        source_programs=['blastp'],
        notes=['Identity excludes columns with a gap in either sequence.'],
    )

results = {}
(outdir / 'alignments').mkdir(exist_ok=True)
for accession, rec in records.items():
    hits = pipeline.run_blast(rec.sequence, sequence_type='PROTEIN', program='blastp')
    nonself = [h for h in hits if h.accession != accession]
    analyzed = analyze_hits(nonself)
    top_hits = analyzed['ranked_hits'][:5]
    domains = pipeline.annotate_domains(rec.sequence, [h.description for h in top_hits])
    alignment_summary = None
    if len(top_hits) >= 2 and all(h.accession in records for h in top_hits[:2]):
        compared_ids = [h.accession for h in top_hits[:2]]
        seqs = [(accession, rec.sequence)] + [(cid, records[cid].sequence) for cid in compared_ids]
        alignment_text = pipeline.run_alignment(seqs, program='mafft')
        (outdir / 'alignments' / f'{accession}.fasta').write_text(alignment_text, encoding='utf-8')
        alignment_summary = alignment_summary_from_fasta(alignment_text, accession, compared_ids)
    hypothesis = pipeline.inference.infer(
        rec,
        top_hits,
        domains,
        analyzed['consensus_terms'],
        alignment_summary=alignment_summary,
    )
    results[accession] = {
        'label': metadata[accession]['label'],
        'header': metadata[accession]['header'],
        'length': len(rec.sequence),
        'top_hits': [
            {
                'accession': h.accession,
                'description': h.description,
                'organism': h.organism,
                'identity': h.identity,
                'coverage': h.coverage,
                'evalue': h.evalue,
                'bitscore': h.bitscore,
                'classification': getattr(h, 'classification', None),
            }
            for h in top_hits
        ],
        'consensus_terms': analyzed['consensus_terms'],
        'domains': [d.__dict__ for d in domains],
        'alignment_summary': alignment_summary.__dict__ if alignment_summary else None,
        'function_hypothesis': hypothesis.__dict__,
    }

(outdir / 'results.json').write_text(json.dumps(results, indent=2), encoding='utf-8')

lines = []
lines.append('# Coronavirus accessory protein mini-panel')
lines.append('')
lines.append('Question: Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?')
lines.append('')
for accession, result in results.items():
    lines.append(f'## {result["label"]} ({accession})')
    lines.append(result['header'])
    lines.append(f'Length: {result["length"]} aa')
    if result['top_hits']:
        lines.append('Top non-self BLASTP hits:')
        for hit in result['top_hits']:
            lines.append(f'- {hit["accession"]}: {hit["description"]} | {hit["identity"]:.1f}% id | {hit["coverage"]:.1f}% cov | e={hit["evalue"]:.2g}')
    else:
        lines.append('Top non-self BLASTP hits: none in panel after self-hit removal')
    if result['alignment_summary']:
        s = result['alignment_summary']
        lines.append(f'Alignment mean identity to query across {s["sequence_count"]-1} homologs: {s["mean_identity_to_query"]:.2f}%')
    else:
        lines.append('Alignment: not run (fewer than 2 non-self homologs in panel)')
    lines.append('Function summary: ' + result['function_hypothesis']['summary'])
    lines.append('')
(outdir / 'summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

labels = {}
for accession, result in results.items():
    hit_count = len(result['top_hits'])
    if hit_count >= 2:
        mean_id = mean(h['identity'] for h in result['top_hits'][:2])
        labels[accession] = 'conserved-family signal' if mean_id >= 35 else 'divergent-family signal'
    elif hit_count == 1:
        labels[accession] = 'lineage-restricted signal'
    else:
        labels[accession] = 'orphan/lineage-restricted signal'
(outdir / 'panel_classification.json').write_text(json.dumps(labels, indent=2), encoding='utf-8')

(outdir / 'worker_report.md').write_text(
    '\n'.join([
        '# Worker report',
        '',
        f'Output directory: {outdir}',
        'Files: question.txt, metadata.json, corona_accessory_panel.faa, results.json, summary.md, panel_classification.json, alignments/',
        '',
        'Limitations:',
        '- This is a mini-panel fallback, not the stock Godsgate full workflow.',
        '- hmmscan/Pfam annotations may fall back to keyword heuristics if Pfam is unavailable.',
        '- BLAST search is against a custom local accessory-protein panel, not full nr.',
        '- Functional summaries are heuristic because Hermes inference was disabled.',
    ]) + '\n',
    encoding='utf-8'
)

print(json.dumps({'outdir': str(outdir), 'labels': labels}, indent=2))
