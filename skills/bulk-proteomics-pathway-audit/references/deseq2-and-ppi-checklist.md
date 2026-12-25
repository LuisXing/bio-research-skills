# Bulk RNA-seq, Proteomics & PPI Audit Checklist

## 1. Input Format & Count-Matrix Verification

| Check | Failure Mode | Required Safeguard |
| :--- | :--- | :--- |
| `.xls` / `.xls.xls` extension | `readxl::read_excel()` crashes on vendor TSV exports | Peek first 3 lines as text; if tab-delimited, load with `readr::read_tsv()`. |
| Fractional counts (RSEM/Kallisto) | `DESeq2` rejects non-integers | Prefer `tximport` from quant files; if only expected-count matrix exists, round explicitly, log max rounding delta, and verify `storage.mode(mat) == "integer"`. |
| TPM / FPKM table | Ad-hoc ratio used instead of DE model | Warn user that TPM ratios lack negative-binomial dispersion control; request raw counts before running `DESeq2`. |
| Sample naming (e.g., `Treat1–5` vs `Ctrl1–5`) | Assuming paired design from matching numerals | Explicitly ask user whether samples are paired or independent biological replicates. |
| Outlier removal | Silent deletion changes DEG list | Keep full-cohort results intact; place outlier-excluded sensitivity run in a separate timestamped/named subfolder and compare both. |

## 2. Proteomics Normalization & Missing Values

- **Log2 check**: If max values are `> 100`, data are likely linear intensities and require `log2(x)` transformation before median centering and `limma`.
- **Median normalization**: Shifts each sample's log2 distribution to a common median to correct loading/injection volume drift without distorting variance structure.
- **NA policy**: Clearly report missingness per protein per group. Distinguish missing-at-random (MAR) from left-censored below-detection (MNAR); never silently replace `NA` with `0` before log-transforming or averaging.

## 3. STRING PPI Hub & MCODE Ligand-Receptor Audit

1. **Consensus Hub Metrics**: Compute and save all individual centralities (`Degree`, `Weighted_Degree`, `Betweenness`, `Closeness`, `Eigenvector`, `PageRank`, `MCC`) plus `mean_rank` rather than cherry-picking one metric.
2. **Dual Filtering**: Rank candidates by both **abundance percentile** and **`|log2FC|`** so low-abundance artifacts do not dominate.
3. **Role Classification Gate**: Tag each candidate before cross-omics receptor lookup:
   - `Secreted_Ligand` (canonical extracellular ligand)
   - `Secreted_Cargo_or_Enzyme` (conservative receptor interpretation)
   - `Membrane_Receptor_or_Adhesion` (do **not** treat as unidirectional secreted ligand without interaction evidence)
   - `Intracellular_Enzyme_or_Structural` (exclude from extracellular ligand-receptor claims)
4. **Receiver Validation**: Check receptor expression in target scRNA-seq cluster (`pct.expressed`, mean expression, disease vs control shift) **and** downstream pathway module score in the **entire** target cluster (not only receptor-positive cells, unless explicitly comparing receptor+ vs receptor-).

## 4. Public GEO Cohort Validation Matrix

Record this table for every external cohort before making cross-cohort claims:

| Cohort (GSE) | Specimen (Whole Tissue vs Purified Cell) | Disease Arm (n) | Control Arm & Source (n) | Data Type (Raw Counts / TPM / Microarray) | Target Direction & FDR | Confounders / Limitations |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| `GSE_example` | Whole tissue vs LCM cells | n=? | Healthy donor / adjacent normal (n=?) | Raw counts (`DESeq2`) | `log2FC`, `FDR` | Tissue composition / stage |
