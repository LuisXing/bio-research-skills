# cCRE & TSS-Upstream Motif Screening: Methods and I/O Contract

## Fixed Reproducible Preset (Mouse `mm10`)

| Resource | Default Pinned Source |
| :--- | :--- |
| Reference genome | Mouse `mm10` |
| Transcripts | [UCSC GENCODE M25 genePredExt](https://hgdownload.soe.ucsc.edu/goldenPath/mm10/database/wgEncodeGencodeCompVM25.txt.gz) |
| cCRE registry | [ENCODE mm10 cCRE V4 BED](https://users.moore-lab.org/ENCODE-cCREs/Supplementary-Data/Supplementary-Data-2.mm10-cCREs-V4.bed.gz) |
| Motif library | [JASPAR2026 CORE vertebrates non-redundant](https://jaspar.elixir.no/download/data/2026/CORE/JASPAR2026_CORE_vertebrates_non-redundant_pfms_jaspar.txt) (1,019 models) |
| Sequence API | [UCSC sequence API](https://api.genome.ucsc.edu/getData/sequence) (`genome`, `chrom`, `start`, `end`) |

- If a URL changes, verify an official replacement; never silently swap genome builds or species.
- Record SHA-256 digests, access timestamps, model counts, and parameters in `manifest.json`; filenames alone do not establish provenance.
- For human (`hg38`) or other assemblies, pass `--genome`, `--transcripts`, `--ccres`, `--motifs`, and `--expected-models` explicitly (no silent `liftOver`).

## Input Formats

- **Transcripts**: UCSC `genePredExt` (with leading bin column: transcript=1, chr=2, strand=3, txStart=4, txEnd=5, symbol=12) or CSV (`gene,transcript,chrom,strand,start,end`). Coordinates are **0-based, half-open** (`length = end - start`).
- **cCREs**: 6-column ENCODE V4 BED (`chrom,start,end,DHS_id,cCRE_id,class`) or CSV (`chrom,start,end,ccre,class`). Filtered strictly to `PLS` and `pELS`.
- **DE table**: CSV or TSV with `--symbol-col`, `--lfc-col`, `--padj-col`. Blank, NA, or `-` symbols are excluded and logged; duplicate normalized symbols raise an error instead of arbitrarily keeping the first row. Pass `--padj-max` and `--abs-lfc-min` when providing an unfiltered full-genome DE table.

## Scoring & Exact Tail-Probability Cutoff

For motif column $j$ with four-base counts $c$:

$$p = \frac{c + 0.8}{\sum c + 3.2}, \quad w = \log_2\left(\frac{p}{0.25}\right)$$

1. Discretize each entry via `np.rint(w * 1000)` (`0.001`-bit bins); use the exact same integer matrix for both DP threshold calculation and sequence scanning.
2. Compute exact discrete score distribution under uniform i.i.d. background (`0.25` per base) via dynamic programming, selecting the lowest integer cutoff with $P(\text{score} \ge \text{cutoff}) \le \text{FPR}$ (default `1e-4`).
3. Windows containing `N` or ambiguous bases are skipped.
4. **Interpretation warning**: Per-model `FPR = 1e-4` is the single-window, single-strand background false-positive rate — it is **not** a binding probability and **not** a genome-wide FDR across 1,019 models. It also differs mathematically from JASPAR's web relative-score cutoff (e.g., 80%/85% of min–max score range).

## Region Views & Deduplication

Deduplicate hits on `(gene, chrom, start, end, strand, model)` across overlapping windows while retaining all `region_ids` and `source_types`:

- `ccre`: hits originating from at least one transcript-overlapping `PLS`/`pELS`.
- `upstream`: hits originating from at least one TSS-upstream window.
- `combined`: union of all deduplicated hits.
- `ccre_supported`: deduplicated hits whose full `[start, end)` interval is **completely contained** within any `PLS`/`pELS` in the cCRE registry (partial overlap is not counted as full support).

## Output Artifacts

- `transcripts.csv`, `regions.csv`, `regions.fa`: resolved coordinates and verified genomic `+`-strand sequences.
- `model_thresholds.csv`: model ID, motif name, width, bit threshold, exact achieved background tail probability.
- `hits_per_region.csv`, `all_hits.csv`, `matched_TF_hits.csv`: raw hits, deduplicated hits, and DE-matched TF hits.
- `region_summary.csv`, `gene_summary.csv`: counts per region and per gene across all four views.
- `{ccre,upstream,combined,ccre_supported}_TF_summary.csv` plus `_candidates_all.csv`, `_candidates_down.csv`, `_candidates_down_excluding_self.csv`.
- `manifest.json`: SHA-256 hashes, parameters, package versions, and audit counts.

Never commit private DE tables, sequence caches, API keys, or real study outputs into a public skill repository.
