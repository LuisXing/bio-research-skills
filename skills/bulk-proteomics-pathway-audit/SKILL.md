---
name: bulk-proteomics-pathway-audit
description: >-
  Rigorous bulk RNA-seq and proteomics differential expression, outlier sensitivity analysis,
  GO/KEGG/GSEA pathway enrichment, STRING PPI hub/MCODE ligand-receptor screening, and public
  GEO cross-cohort validation. Use when analyzing bulk count or proteomics tables, checking
  whether `.xls` exports are actually TSV, running DESeq2/limma with outlier sensitivity checks,
  screening STRING/MCODE modules for candidate ligands, or validating targets in public GEO cohorts.
---

# Bulk RNA-seq, Proteomics, Pathway & PPI Audit Workflow

A standard-first workflow for bulk transcriptomics, label-free/TMT proteomics, pathway enrichment, PPI hub/module screening, and external GEO validation.

## Core Rules

1. **Inspect raw file format first**: Vendor exports named `.xls` or `.xls.xls` are frequently plain **TSV** text files, not binary Excel workbooks. Always inspect magic bytes / first 3 lines before choosing `readr::read_tsv()` vs `readxl::read_excel()`.
2. **Use official count-based DE methods**: For bulk RNA-seq, run official **`DESeq2`** (or `edgeR`) on **raw integer counts** (round estimated expected counts from RSEM/Salmon/tximport only via documented `tximport` or explicit rounding and log it). **Never substitute TPM/FPKM fold-change ratios** for count-based DE modeling.
3. **Confirm experimental design before fitting**: Always verify with the user whether replicates are independent biological replicates or paired (e.g., matching sample numbers `A1–A5` vs `B1–B5` does **not** automatically mean paired!) and whether batch or collection-time covariates exist.
4. **Never silently drop samples**: If PCA or sample correlation exposes outlier samples, report **both** the full-cohort analysis and the outlier-excluded sensitivity analysis side by side, documenting exact sample IDs removed and why.
5. **Honor requested pathway databases**: When the user requests a specific curated database (e.g., MSigDB Hallmark, KEGG, Reactome, or QIAGEN IPA), do not silently swap it for another library without flagging the substitution first.

---

## Workflow

### Step 1: Input Verification & Experimental Design Confirmation

Before fitting models:
- Check dimensions, duplicate gene/protein IDs, missing symbols (`NA`, `""`, `"-"`), and whether expression columns are raw counts, expected fractional counts, TPM/FPKM, or log2-transformed proteomics intensities.
- Confirm:
  - Sample-to-group mapping and contrast direction (`Treatment / Control`, so positive `log2FC` means higher in Treatment).
  - Independent vs paired design, and known batch variables.
  - Pre-filtering rule (e.g., `rowSums(counts >= 10) >= min_group_size`) and significance cutoffs (`padj < 0.05`, `|log2FC| >= 1` or user-specified).

### Step 2: Bulk RNA-seq (`DESeq2`) & Proteomics Normalization / DE

Consult [references/deseq2-and-ppi-checklist.md](./references/deseq2-and-ppi-checklist.md) for detailed statistical gates.

- **Bulk RNA-seq**:
  1. Fit `DESeq2::DESeq()` on raw counts.
  2. Export PCA (VST/rlog), sample-to-sample distance heatmap, full unthresholded DE table (preserving `baseMean`, `log2FoldChange`, `lfcSE`, `stat`, `pvalue`, `padj`), and filtered DEG table.
  3. If PCA flags clear outliers, ask/confirm before creating an outlier-excluded sensitivity run in a **separate output folder** (never overwrite full-cohort outputs).
- **Proteomics**:
  1. Inspect missingness (`NA` rate per protein and per group), distribution skewness, and whether intensities are already log2-transformed.
  2. Apply transparent normalization (e.g., sample-wise median normalization on log2 intensities) and document NA handling (left-censored MNAR imputation vs complete-case filtering — never hide imputation assumptions).
  3. Run `limma` moderated t-test (with BH FDR) and map UniProt/RefSeq accessions cleanly to official gene symbols while preserving original accession IDs.

### Step 3: Pathway Enrichment (GO / KEGG / GSEA) & Bilingual Tables

1. **ORA (GO / KEGG)**: Always pass an explicit **measured background universe** (all expressed/detected genes in the dataset), not the whole genome by default.
2. **Local KEGG Mapping Files**: When using offline KEGG TSV maps (e.g., `mmu_pathways.tsv`, `mmu_pathway_gene_links.tsv`), check whether headers exist; many local KEGG dumps have **no header** and require `col_names = FALSE`.
3. **GSEA vs Module Intensity**: Clearly explain that GSEA **NES** measures *relative enrichment / rank shift* between two groups — complement NES with per-sample gene-set scores (`ssGSEA` / `GSVA` / `UCell` / mean VST) when the user asks about absolute pathway activity.
4. **Bilingual Deliverable**: When preparing results for Chinese-speaking research teams, include an optional Chinese pathway-name translation column or companion sheet alongside official English term IDs (`GO:xxxxxxx`, `mmuXXXXX` / `hsaXXXXX`).

### Step 4: STRING PPI Hub & MCODE Ligand-Receptor Screening

When prioritizing candidate proteins from PPI networks (STRING exports):
1. Compute multi-centrality rankings in R (`igraph`: Degree, Weighted Degree, Betweenness, Closeness, Eigenvector, PageRank, and MCC) and combine via consensus average rank to extract Top-K hubs.
2. Cross-check hubs and MCODE modules against **proteomics abundance percentile AND fold change** (avoid picking trace-abundance noise with inflated ratios).
3. **Strict Ligand vs Receptor Role Audit**:
   - When screening secreted/vesicle cargo for ligands acting on target-cell receptors in scRNA-seq, **verify each protein's biological role**!
   - Do **not** force transmembrane receptors (e.g., `ICAM1`, `CD36`) or intracellular metabolic enzymes into a "secreted ligand" slot.
   - Verify not only receptor presence in the target cluster, but also **disease-vs-control direction** and **downstream signaling response modules** in the receiver cell population.

### Step 5: Public GEO Cross-Cohort Validation

When downloading and validating targets across external public GEO cohorts:
1. Verify **exact biological specimen type** before interpreting results: many GEO entries mentioning a cell type in the title actually profile **whole bulk tissue**, not purified cells (e.g., whole liver vs laser-capture microdissected hepatocytes).
2. Audit control provenance (healthy donor vs adjacent non-lesional resection vs transplant donor) and sample size per arm.
3. Re-normalize raw counts uniformly with `DESeq2` where available rather than mixing author-supplied FPKM with raw-count tables.
4. Report concordance transparently across all downloaded cohorts — including cohorts showing null or discordant trends.

---

## Verification Before Delivery

- Verify exported CSV/XLSX tables contain exact sample counts, contrast direction labels, and filter thresholds.
- Verify every figure panel uses the exact target population CSV (e.g., all cells of a cluster vs only receptor-positive subset — never mix panel data sources silently).
- Save both high-DPI `.png` and vector `.pdf` alongside reproducible scripts and `sessionInfo()`.
