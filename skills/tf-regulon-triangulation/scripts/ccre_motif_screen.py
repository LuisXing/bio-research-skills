"""Reproducible cCRE / TSS-upstream motif screening. Python >=3.10."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

URLS = {
    'transcripts': 'https://hgdownload.soe.ucsc.edu/goldenPath/mm10/database/wgEncodeGencodeCompVM25.txt.gz',
    'ccres': 'https://users.moore-lab.org/ENCODE-cCREs/Supplementary-Data/Supplementary-Data-2.mm10-cCREs-V4.bed.gz',
    'motifs': 'https://jaspar.elixir.no/download/data/2026/CORE/JASPAR2026_CORE_vertebrates_non-redundant_pfms_jaspar.txt',
}
KEY = ['gene', 'chrom', 'start', 'end', 'strand', 'model']
HIT_COLS = KEY + ['motif', 'matched_sequence', 'score_bits', 'region_id', 'source_type']
REGION_COLS = ['gene', 'region_id', 'source_type', 'class', 'chrom', 'start', 'end', 'gene_strand', 'transcripts']


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def session():
    s = requests.Session()
    s.mount('https://', HTTPAdapter(max_retries=Retry(total=4, backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504])))
    return s


def resource(kind, supplied, out, offline):
    if supplied:
        path = Path(supplied).resolve()
        if not path.is_file():
            raise ValueError(f'Missing {kind}: {path}')
        return path
    path = out / 'sources' / URLS[kind].rsplit('/', 1)[-1]
    if not path.exists():
        if offline:
            raise ValueError(f'Offline resource missing: {path}')
        path.parent.mkdir(parents=True, exist_ok=True)
        with session().get(URLS[kind], stream=True, timeout=120) as response:
            response.raise_for_status()
            temp = path.with_suffix(path.suffix + '.part')
            with temp.open('wb') as f:
                for chunk in response.iter_content(1024 * 1024):
                    f.write(chunk)
            temp.replace(path)
    return path


def lines(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8-sig') as f:
        yield from f


def intervals_valid(frame):
    for col in ['start', 'end']:
        vals = pd.to_numeric(frame[col], errors='raise')
        if not np.isfinite(vals).all() or not (vals == np.floor(vals)).all():
            raise ValueError('Coordinates must be finite integers')
        frame[col] = vals.astype('int64')
    if ((frame.start < 0) | (frame.end <= frame.start)).any():
        raise ValueError('Invalid half-open interval')
    return frame


def transcripts(path, genes):
    if str(path).lower().endswith('.csv'):
        frame = pd.read_csv(path)
        frame = frame.loc[frame.gene.isin(genes), ['gene', 'transcript', 'chrom', 'strand', 'start', 'end']].copy()
    else:
        rows = []
        for line in lines(path):
            r = line.rstrip().split('\t')
            if len(r) > 12 and r[12] in genes:
                rows.append([r[12], r[1], r[2], r[3], r[4], r[5]])
        frame = pd.DataFrame(rows, columns=['gene', 'transcript', 'chrom', 'strand', 'start', 'end'])
    missing = set(genes) - set(frame.gene)
    if missing:
        raise ValueError(f'Target symbols absent from annotation (exact match): {sorted(missing)}')
    if not frame.strand.isin(['+', '-']).all():
        raise ValueError('Transcript strand must be + or -')
    return intervals_valid(frame).drop_duplicates().reset_index(drop=True)


def registry(path, chromosomes):
    if str(path).lower().endswith('.csv'):
        frame = pd.read_csv(path)
    else:
        rows = []
        for line in lines(path):
            if not line.strip() or line.startswith(('#', 'track', 'browser')):
                continue
            r = line.split()
            if len(r) != 6:
                raise ValueError('Expected mm10 V4 six-column BED or documented CSV')
            if r[0] in chromosomes and r[5] in {'PLS', 'pELS'}:
                rows.append([r[0], r[1], r[2], r[4], r[5]])
        frame = pd.DataFrame(rows, columns=['chrom', 'start', 'end', 'ccre', 'class'])
    frame = frame.loc[frame.chrom.isin(chromosomes) & frame['class'].isin(['PLS', 'pELS']), ['chrom', 'start', 'end', 'ccre', 'class']].copy()
    return intervals_valid(frame).drop_duplicates().reset_index(drop=True)


def make_regions(tx, cc, mode, upstream):
    rows = []
    if mode in {'ccre', 'combined'}:
        for gene, group in tx.groupby('gene', sort=False):
            mask = np.zeros(len(cc), dtype=bool)
            for t in group.itertuples(index=False):
                mask |= ((cc.chrom == t.chrom) & (cc.start < t.end) & (cc.end > t.start)).to_numpy()
            for c in cc.loc[mask].itertuples(index=False):
                matches = group[(group.chrom == c.chrom) & (group.start < c.end) & (group.end > c.start)]
                if not matches.empty:
                    rows.append([gene, c.ccre, 'ccre', getattr(c, '_4'), c.chrom, c.start, c.end,
                                 '|'.join(sorted(set(matches.strand))), '|'.join(sorted(set(matches.transcript)))])
    if mode in {'upstream', 'combined'}:
        windows = {}
        for t in tx.itertuples(index=False):
            start, end = (max(0, t.start - upstream), t.start) if t.strand == '+' else (t.end, t.end + upstream)
            if start == end:
                continue
            key = (t.gene, t.chrom, start, end, t.strand)
            windows.setdefault(key, set()).add(t.transcript)
        for (gene, chrom, start, end, strand), names in windows.items():
            rid = f'UP_{chrom}_{start}_{end}_{strand}'
            rows.append([gene, rid, 'upstream', 'upstream', chrom, start, end, strand, '|'.join(sorted(names))])
    frame = pd.DataFrame(rows, columns=REGION_COLS).drop_duplicates()
    frame['length'] = frame.end - frame.start
    return frame.reset_index(drop=True)


def cache_path(cache, genome, chrom, start, end):
    identity = f'{genome}:{chrom}:{int(start)}:{int(end)}'
    return Path(cache) / (hashlib.sha256(identity.encode()).hexdigest() + '.json')


def get_sequence(row, genome, cache, offline):
    path = cache_path(cache, genome, row.chrom, row.start, row.end)
    if path.exists():
        obj = json.loads(path.read_text(encoding='utf-8'))
    else:
        if offline:
            raise ValueError(f'Offline sequence missing: {path.name}')
        response = session().get('https://api.genome.ucsc.edu/getData/sequence',
            params=dict(genome=genome, chrom=row.chrom, start=int(row.start), end=int(row.end)), timeout=90)
        response.raise_for_status()
        obj = response.json()
    if (obj.get('genome'), obj.get('chrom'), obj.get('start'), obj.get('end')) != (genome, row.chrom, row.start, row.end):
        raise ValueError(f'Sequence metadata mismatch: {row.chrom}:{row.start}-{row.end}')
    seq = obj['dna'].upper()
    if len(seq) != row.end - row.start or not set(seq) <= set('ACGTN'):
        raise ValueError(f'Sequence length/alphabet mismatch: {path.name}')
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj), encoding='utf-8')
    return seq


def read_motifs(path, expected):
    models = []
    for block in Path(path).read_text(encoding='utf-8-sig').strip().split('>')[1:]:
        part = block.strip().splitlines()
        mid, name = part[0].split(maxsplit=1)
        if len(part) != 5 or [s.strip()[0] for s in part[1:]] != list('ACGT'):
            raise ValueError(f'Invalid JASPAR matrix: {mid}')
        counts = np.array([list(map(float, re.search(r'\[(.*)\]', s)[1].split())) for s in part[1:]]).T
        if counts.ndim != 2 or not len(counts) or not np.isfinite(counts).all() or (counts < 0).any():
            raise ValueError(f'Invalid counts: {mid}')
        models.append((mid, name.strip(), counts))
    if len(models) != expected or len({m[0].split('.')[0] for m in models}) != expected:
        raise ValueError(f'Expected {expected} distinct model IDs; got {len(models)}')
    return models


def threshold(matrix, fpr):
    offsets = matrix.min(axis=1)
    probability = np.ones(1)
    for column in matrix - offsets[:, None]:
        updated = np.zeros(len(probability) + column.max())
        for shift in column:
            updated[shift:shift + len(probability)] += probability * .25
        probability = updated
    tail = np.cumsum(probability[::-1])[::-1]
    cutoff = int(np.searchsorted(-tail, -fpr, side='left'))
    return int(cutoff + offsets.sum()), float(tail[cutoff]) if cutoff < len(tail) else 0.


def scan_sequence(seq, bins, cutoff):
    lookup = np.full(256, 4, dtype=int)
    lookup[list(b'ACGT')] = np.arange(4)
    width = len(bins)
    if len(seq) < width:
        return
    windows = np.lib.stride_tricks.sliding_window_view(lookup[np.frombuffer(seq.encode(), dtype='uint8')], width)
    valid = (windows < 4).all(axis=1)
    for strand, matrix in [('+', bins), ('-', bins[::-1, ::-1])]:
        scores = np.pad(matrix, ((0, 0), (0, 1)))[np.arange(width), windows].sum(axis=1)
        for pos in np.flatnonzero(valid & (scores >= cutoff)):
            match = seq[pos:pos + width]
            if strand == '-':
                match = match.translate(str.maketrans('ACGT', 'TGCA'))[::-1]
            yield int(pos), strand, match, int(scores[pos])


def scan(regions, seqs, models, pseudocount, fpr, scale):
    hits, thresholds = [], []
    for i, (mid, name, counts) in enumerate(models, 1):
        pwm = np.log2(4 * (counts + pseudocount) / (counts.sum(axis=1)[:, None] + 4 * pseudocount))
        bins = np.rint(pwm * scale).astype('int64')
        cutoff, tail = threshold(bins, fpr)
        thresholds.append([mid, name, len(bins), cutoff / scale, tail])
        for row, seq in zip(regions.itertuples(index=False), seqs):
            for pos, strand, match, score in scan_sequence(seq, bins, cutoff):
                hits.append([row.gene, row.chrom, row.start + pos, row.start + pos + len(bins), strand,
                             mid, name, match, score / scale, row.region_id, row.source_type])
        if i % 100 == 0:
            print(f'Scanned {i}/{len(models)} models', flush=True)
    return (pd.DataFrame(hits, columns=HIT_COLS),
            pd.DataFrame(thresholds, columns=['model', 'motif', 'width', 'threshold_bits', 'background_tail']))


def unique_hits(raw, cc):
    cols = KEY + ['motif', 'matched_sequence', 'score_bits', 'region_ids', 'source_types', 'supporting_ccres', 'hit_id']
    if raw.empty:
        return pd.DataFrame(columns=cols)
    h = raw.groupby(KEY, sort=False, as_index=False).agg(
        motif=('motif', 'first'), matched_sequence=('matched_sequence', 'first'), score_bits=('score_bits', 'first'),
        region_ids=('region_id', lambda s: '|'.join(sorted(set(s)))),
        source_types=('source_type', lambda s: '|'.join(sorted(set(s)))))
    supporting = []
    for row in h.itertuples(index=False):
        match = cc[(cc.chrom == row.chrom) & (cc.start <= row.start) & (cc.end >= row.end)]
        supporting.append('|'.join(sorted(set(match.ccre))))
    h['supporting_ccres'] = supporting
    h['hit_id'] = np.arange(1, len(h) + 1)
    return h


def read_de(args):
    sep = '\t' if Path(args.de).suffix.lower() in {'.tsv', '.txt'} else ','
    df = pd.read_csv(args.de, sep=sep, usecols=[args.symbol_col, args.lfc_col, args.padj_col])
    df.columns = [dict(zip([args.symbol_col, args.lfc_col, args.padj_col], ['Symbol', 'log2FC', 'padj']))[c] for c in df.columns]
    original_count = len(df)
    missing = df.Symbol.isna() | df.Symbol.astype(str).str.strip().isin(['', '-'])
    missing_count = int(missing.sum())
    if missing_count:
        print(f'DE symbol unavailable in {missing_count} rows; excluded from symbol matching', flush=True)
    df = df.loc[~missing].copy()
    df['key'] = df.Symbol.astype(str).str.strip().str.upper()
    if (df.key == '').any() or df.key.duplicated().any():
        raise ValueError('DE table has blank/duplicate normalized symbols; resolve explicitly')
    for col in ['log2FC', 'padj']:
        df[col] = pd.to_numeric(df[col], errors='raise')
    if not np.isfinite(df.log2FC).all():
        raise ValueError('DE log2FC must be finite')
    if ((df.padj.dropna() < 0) | (df.padj.dropna() > 1)).any():
        raise ValueError('Invalid adjusted p-values')
    if args.padj_max is not None:
        df = df[df.padj < args.padj_max]
    if args.abs_lfc_min is not None:
        df = df[df.log2FC.abs() > args.abs_lfc_min]
    return df, original_count, missing_count


def match_tf(h, de):
    expanded = h.assign(key=h.motif.str.split('::')).explode('key')
    expanded['key'] = expanded.key.str.strip().str.upper()
    return expanded.drop_duplicates(['hit_id', 'key']).merge(de, on='key', how='inner', validate='many_to_one')


def save(df, out, name):
    df.to_csv(out / f'{name}.csv', index=False, encoding='utf-8-sig')


def summarize(h, matched, regions, raw, genes, minimum, out):
    region_rows = []
    matched_ids = set(matched.hit_id)
    hit_map = h[KEY + ['hit_id']]
    mapped = raw.merge(hit_map, on=KEY, how='left', validate='many_to_one')
    for r in regions.itertuples(index=False):
        ids = set(mapped.loc[(mapped.gene == r.gene) & (mapped.region_id == r.region_id), 'hit_id'])
        region_rows.append([r.gene, r.region_id, r.source_type, len(ids), len(ids & matched_ids),
                            matched.loc[matched.hit_id.isin(ids), 'key'].nunique()])
    save(pd.DataFrame(region_rows, columns=['gene', 'region_id', 'source_type', 'all_hits', 'DE_matched_hits', 'TF_count']), out, 'region_summary')
    gene_rows, counts = [], {}
    for mode in ['ccre', 'upstream', 'combined', 'ccre_supported']:
        if mode == 'combined':
            view = h
        elif mode == 'ccre_supported':
            view = h[h.supporting_ccres != '']
        else:
            view = h.loc[h.source_types.str.split('|').map(lambda v: mode in v).astype(bool)]
        m = matched[matched.hit_id.isin(view.hit_id)]
        for gene in genes:
            gm = m[m.gene == gene]
            gene_rows.append([mode, gene, int((view.gene == gene).sum()), gm.hit_id.nunique(), gm.key.nunique()])
        rows = []
        for key, group in m.groupby('key', sort=True):
            row = group.iloc[0]
            per_gene = [group.loc[group.gene == g, 'hit_id'].nunique() for g in genes]
            rows.append([row.Symbol, key, group.gene.nunique(), '|'.join(sorted(set(group.gene))),
                         group.hit_id.nunique(), row.log2FC, row.padj,
                         'down' if row.log2FC < 0 else 'up' if row.log2FC > 0 else 'unchanged'] + per_gene)
        tf = pd.DataFrame(rows, columns=['Symbol', 'key', 'n_genes', 'genes', 'unique_model_hits', 'log2FC', 'padj', 'direction'] + [f'hits_{g}' for g in genes])
        common = tf[tf.n_genes >= minimum]
        down = common[common.direction == 'down']
        save(tf, out, mode + '_TF_summary')
        save(common, out, mode + '_candidates_all')
        save(down, out, mode + '_candidates_down')
        save(down[~down.key.isin([g.upper() for g in genes])], out, mode + '_candidates_down_excluding_self')
        counts[mode] = {'hits': len(view), 'TFs': len(tf), 'candidates': len(common), 'down_candidates': len(down)}
    save(pd.DataFrame(gene_rows, columns=['view', 'gene', 'all_hits', 'DE_matched_hits', 'TF_count']), out, 'gene_summary')
    return counts


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--genes', nargs='+', required=True)
    p.add_argument('--de', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--mode', choices=['ccre', 'upstream', 'combined'], default='ccre')
    p.add_argument('--genome', default='mm10')
    p.add_argument('--upstream-bp', type=int, default=2000)
    p.add_argument('--min-targets', type=int)
    for kind in URLS:
        p.add_argument('--' + kind)
    p.add_argument('--sequence-cache')
    p.add_argument('--offline', action='store_true')
    p.add_argument('--expected-models', type=int, default=1019)
    p.add_argument('--pseudocount', type=float, default=.8)
    p.add_argument('--fpr', type=float, default=1e-4)
    p.add_argument('--score-scale', type=int, default=1000)
    p.add_argument('--symbol-col', default='Symbol')
    p.add_argument('--lfc-col', default='log2FoldChange')
    p.add_argument('--padj-col', default='padj')
    p.add_argument('--padj-max', type=float)
    p.add_argument('--abs-lfc-min', type=float)
    return p


def run(args):
    started = datetime.now(timezone.utc).isoformat()
    genes = list(dict.fromkeys(args.genes))
    minimum = args.min_targets if args.min_targets is not None else len(genes)
    if not 1 <= minimum <= len(genes) or args.upstream_bp < 1 or not 0 < args.fpr < 1 or args.pseudocount <= 0 or args.score_scale < 1:
        raise ValueError('Invalid minimum targets, window, pseudocount, FPR or scale')
    if args.genome != 'mm10' and not all(getattr(args, k) for k in URLS):
        raise ValueError('Non-mm10 requires explicit matching transcripts, ccres and motifs')
    out = Path(args.out).resolve()
    if (out / 'manifest.json').exists():
        raise ValueError('Output already completed; choose a new output directory')
    out.mkdir(parents=True, exist_ok=True)
    de, original_de_count, missing_symbol_count = read_de(args)
    paths = {k: resource(k, getattr(args, k), out, args.offline) for k in URLS}
    models = read_motifs(paths['motifs'], args.expected_models)
    tx = transcripts(paths['transcripts'], genes)
    cc = registry(paths['ccres'], set(tx.chrom))
    regions = make_regions(tx, cc, args.mode, args.upstream_bp)
    support_mask = np.zeros(len(cc), dtype=bool)
    for r in regions.itertuples(index=False):
        support_mask |= ((cc.chrom == r.chrom) & (cc.start < r.end) & (cc.end > r.start)).to_numpy()
    cc = cc.loc[support_mask].copy()
    save(tx, out, 'transcripts')
    save(regions, out, 'regions')
    unique = regions[['chrom', 'start', 'end']].drop_duplicates()
    cache = Path(args.sequence_cache) if args.sequence_cache else out / 'sequence_cache'
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(lambda r: get_sequence(r, args.genome, cache, args.offline), unique.itertuples(index=False)))
    seq_map = dict(zip(unique.itertuples(index=False, name=None), values))
    seqs = [seq_map[(r.chrom, r.start, r.end)] for r in regions.itertuples(index=False)]
    (out / 'regions.fa').write_text(''.join(f'>{r.gene}|{r.region_id} {args.genome}:{r.chrom}:{r.start}-{r.end} source={r.source_type}\n{s}\n'
        for r, s in zip(regions.itertuples(index=False), seqs)), encoding='utf-8')
    raw, thresholds = scan(regions, seqs, models, args.pseudocount, args.fpr, args.score_scale)
    h = unique_hits(raw, cc)
    matched = match_tf(h, de)
    for name, frame in [('model_thresholds', thresholds), ('hits_per_region', raw), ('all_hits', h), ('matched_TF_hits', matched)]:
        save(frame, out, name)
    counts = summarize(h, matched, regions, raw, genes, minimum, out)
    manifest = {
        'started_utc': started, 'finished_utc': datetime.now(timezone.utc).isoformat(),
        'parameters': vars(args), 'effective_genes': genes, 'effective_min_targets': minimum,
        'coordinate_system': '0-based half-open; sequence on genomic positive strand',
        'background': {'A': .25, 'C': .25, 'G': .25, 'T': .25},
        'script_sha256': sha(__file__), 'python': sys.version,
        'packages': {k: importlib.metadata.version(k) for k in ['numpy', 'pandas', 'requests']},
        'sources': {k: {'path': str(v), 'sha256': sha(v), 'url': URLS[k] if not getattr(args, k) else None} for k, v in paths.items()},
        'DE_sha256': sha(args.de), 'DE_rows_original': original_de_count, 'DE_rows_used': len(de),
        'DE_missing_symbol_rows_excluded': missing_symbol_count,
        'model_count': len(models), 'region_count': len(regions), 'sequences_length_verified': True,
        'all_background_tails_pass': bool((thresholds.background_tail <= args.fpr).all()),
        'raw_hits': len(raw), 'unique_hits': len(h), 'DE_matched_rows': len(matched), 'views': counts,
        'sequence_sha256': {f'{args.genome}:{c}:{s}-{e}': hashlib.sha256(seq.encode()).hexdigest() for (c, s, e), seq in seq_map.items()},
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'output': str(out), 'models': len(models), 'raw_hits': len(raw), 'unique_hits': len(h), 'views': counts}, ensure_ascii=False, indent=2))
    return manifest


if __name__ == '__main__':
    run(parser().parse_args())
