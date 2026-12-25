---
name: tf-regulon-triangulation
description: >-
  Triangulate candidate upstream transcription factors (TFs) across three independent evidence
  layers: (1) TF and target gene differential expression, (2) regulon target-set activity via
  official decoupleR (ULM / CollecTRI), and (3) DNA-binding regulatory evidence via reproducible
  cCRE/TSS-upstream JASPAR motif screening (included Python CLI + offline unit tests), Signac
  scATAC-seq chromatin accessibility/footprinting, or pySCENIC. Use when predicting upstream
  regulators of differentially expressed genes, verifying candidate TF-target axes, or screening
  promoter/cCRE motifs for ChIP-qPCR design.
---

# Transcription Factor Regulon Triangulation

Integrates transcriptomic, regulon-activity, and sequence/chromatin regulatory layers into one auditable candidate-ranking workflow, preventing overclaiming from sequence-only motif hits or expression-only correlations.

## The Three-Layer Evidence Framework

Never rely on a single layer to claim TF regulation. Build and compare all applicable layers explicitly:

| Layer | Question Answered | Standard Method | What It Cannot Prove Alone |
| :--- | :--- | :--- | :--- |
| **Layer 1: Expression** | Do the TF and its candidate target genes change transcriptionally? | Raw-count `DESeq2` (bulk/pseudobulk) with exact gene symbol matching | Post-translational activation (nuclear translocation, phosphorylation) or direct binding. |
| **Layer 2: Regulon Activity** | Do all known targets of this TF shift coherently as a module? | Official `decoupleR::run_ulm()` with species-matched CollecTRI / DoRothEA prior | Whether a specific target gene is directly bound in the tissue of interest. |
| **Layer 3: Cis-Regulatory Binding** | Are valid TF motifs present in accessible/annotated promoter or cCRE regions of target genes? | (a) Reproducible cCRE + TSS-upstream 2 kb JASPAR motif screening (`scripts/ccre_motif_screen.py`); (b) Signac scATAC-seq DAR motif enrichment / footprinting / `LinkPeaks`; (c) `pySCENIC` co-expression + cisTarget | Physical occupancy in vivo or causal activation/repression without ChIP/CUT&Tag or perturbation. |

---

## Step 1: Layer 1 & Layer 2 — Expression + Official `decoupleR` Activity

1. Start from an official `DESeq2` gene-level statistic table (prefer Wald `stat` column; do not substitute ad-hoc TPM ratios).
2. Run official `decoupleR::run_ulm()` using a species-matched regulatory network (e.g., CollecTRI via `decoupleR::get_collectri(organism = "mouse" | "human")`).
3. Do not silently downgrade official `decoupleR` to custom z-score averages when packages are available.
4. Inspect concordance between Layer 1 (TF mRNA `log2FoldChange`, `padj`) and Layer 2 (`ulm` activity score, `p_value`, BH-adjusted `fdr`):
   - **Concordant TFs** (mRNA and regulon activity move in the same direction) are prime transcriptional candidates.
   - **Discordant / activity-only TFs** (regulon activity shifts while TF mRNA is unchanged) may reflect post-translational control (e.g., nuclear translocation or cofactor recruitment) and should be flagged separately rather than discarded blindly.

---

## Step 2: Layer 3A — Reproducible cCRE & TSS-Upstream Motif Screening

Read [references/ccre-methods.md](./references/ccre-methods.md) before running non-default species or parameters.

The bundled CLI script [scripts/ccre_motif_screen.py](./scripts/ccre_motif_screen.py) connects transcript coordinates, ENCODE PLS/pELS cCREs, UCSC genomic sequences, exact-FPR JASPAR scanning, and differential-expression matching with SHA-256 provenance (`manifest.json`).

### Quick Start (Python >= 3.10, dependencies in `requirements.txt`)

```bash
python scripts/ccre_motif_screen.py \
  --genes TargetGeneA TargetGeneB TargetGeneC \
  --de /path/to/de_table.csv \
  --mode combined \
  --min-targets 2 \
  --out /path/to/results_dir
```

### Modes and Key Rules

- `--mode ccre`: Selects full PLS and pELS cCREs overlapping any transcript interval `[txStart, txEnd)` of each target gene.
- `--mode upstream`: Scans strict `2,000 bp` upstream of every distinct TSS (`[txStart - 2000, txStart)` on `+` strand; `[txEnd, txEnd + 2000)` on `-` strand; **TSS != ATG**).
- `--mode combined` (**recommended**): Scans both cCREs and TSS-upstream windows, deduplicating identical `(gene, chrom, start, end, strand, model)` hits while preserving all source tags and checking `ccre_supported` containment.
- **Exact FPR threshold (not relative score)**: Uses per-base `pseudocount = 0.8`, uniform background `0.25`, integer-discretized PSSM (`scale = 1000`), and dynamic programming to compute exact per-model background tail cutoffs (`FPR <= 1e-4`). Do **not** conflate this with JASPAR web 80%/85% relative-score cutoffs.
- **Compound motifs**: Splits `::` dimers (e.g., `FOSL2::JUN`), normalizes case, and exact-matches against the DE table without silently expanding paralogs or aliases.
- **Version provenance**: Default preset reproduces `mm10 + GENCODE M25 + mm10 cCRE V4 + JASPAR2026 CORE vertebrates (1,019 non-redundant models)`. Never call a pinned preset "latest" permanently; for human (`hg38`) or other genomes, pass explicit local `--transcripts`, `--ccres`, `--motifs`, and `--expected-models`.

### Offline Verification

Always validate the script after any edits using the synthetic-data unit test suite:

```bash
python scripts/test_ccre_motif_screen.py
```

---

## Step 3: Layer 3B — scATAC-seq (Signac) & pySCENIC Integration (When Available)

Consult [references/site-interpretation-and-scatac.md](./references/site-interpretation-and-scatac.md) for detailed procedures:

1. **Two-round CCA label transfer (scRNA -> scATAC)**:
   - Round 1: Transfer broad lineage labels on the global object and filter by prediction score threshold (e.g., `>= 0.60`).
   - Round 2: Transfer fine subcluster labels within the isolated target lineage and apply a stricter confidence filter (e.g., `>= 0.75`) before differential accessibility (DAR) testing.
2. **DAR -> Motif -> Peak-to-Gene intersection**:
   - Explicitly link enriched motifs back to specific DARs and proximal/linked genes (`Signac::LinkPeaks` or `+/- 3 kb` TSS annotation), rather than reporting disconnected motif p-values.
   - Use modern Signac helpers (`StringToGRanges` deprecation awareness) and verify `length(pfm)` matches expected JASPAR count before enrichment.
3. **pySCENIC safeguards**:
   - Document exact cell subsampling rules (or run full target cluster without subsampling when feasible).
   - Never treat AUC/RSS rank alone as proof of direct causal control without checking regulon target overlap and motif support.

---

## Evidence Discipline & ChIP-qPCR Handoff

Read [references/site-interpretation-and-scatac.md](./references/site-interpretation-and-scatac.md) before drafting figures or mechanistic claims:

- Report zero-hit views honestly; never relax thresholds silently to manufacture hits.
- Note that paralogous TF families (e.g., AP-1 `FOS/JUN`, `KLF`, `NFI`, `HNF`) share nearly identical motifs; sequence hits cannot distinguish family members alone.
- When locating candidate ChIP-qPCR regions (~150–200 bp amplicons), label them as **candidate validation regions** until primer specificity, repeat masking, and GC/Tm checks are completed.
- When a user asks whether an upstream signal directly controls a TF without intermediate kinases/adaptors, verify primary experimental literature for the exact species, cell type, stimulus, and readout; if no direct link exists, report "not established" explicitly instead of filling the gap with motif predictions.
