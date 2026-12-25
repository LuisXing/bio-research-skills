---
name: bioinfo-r-engineering
description: >-
  Production-grade, self-contained R script engineering and publication-quality plotting
  standards for bioinformatics (Seurat v5, Bioconductor, DESeq2, ggplot2/ComplexHeatmap/circlize).
  Use when authoring new R analysis scripts, preventing Bioconductor namespace collisions and
  dynamic-column bracket bugs, running Rscript reliably on Windows with custom .libPaths,
  exporting high-contrast journal-ready PNG+PDF figures, or auditing R scripts before delivery.
---

# Bioinformatics R Script Engineering & Publication Plotting Standards

Turn fragile interactive R snippets into reproducible, self-contained, reviewer-ready scripts that run cleanly from disk across Windows and Linux environments.

## Mandatory Script Contract (Every New R Task)

1. **Bilingual Header (New Task Only)**: Open every *new* R task script with one concise Chinese line and one concise English line describing its exact purpose (for quick file indexing; do not repeat on iterative bug-fix edits within the same task).
2. **Self-Contained From Disk**:
   - Never assume an RDS or data frame already exists in memory.
   - Explicitly declare input paths, output directories, key thresholds, and `set.seed(...)` in a top-level `cfg <- list(...)` block.
   - Verify every input file exists (`if (!file.exists(p)) stop(...)`) and inspect real data structure/column names (`miss <- setdiff(need, colnames(df))`) before running models.
3. **Explicit Namespace Qualification**:
   - Bioconductor packages (`AnnotationDbi`, `GenomicRanges`, `IRanges`, `S4Vectors`, `MASS`, `stats`) frequently mask `dplyr` verbs and cause silent or cryptic `unused argument` errors.
   - Always write `dplyr::select()`, `dplyr::filter()`, `dplyr::mutate()`, `dplyr::rename()`, `dplyr::left_join()`, `dplyr::slice()`, and `stats::filter()` explicitly.
4. **Double-Bracket Dynamic Column Assignment Rule**:
   - In R, dynamic column assignment on a `data.frame` or `Seurat` object MUST use **double brackets**: `object[[column_name]] <- value` (never `object[column_name] <- value` or malformed bracket syntax).
   - Audit every dynamic assignment across the entire script before delivery.
5. **Seurat v5 Layer Hygiene**:
   - Check `Layers(obj[["RNA"]])`; call `obj[["RNA"]] <- SeuratObject::JoinLayers(obj[["RNA"]])` before pseudobulk extraction or matrix operations that expect unified `counts`/`data` layers.
   - Use `SeuratObject::LayerData(obj, assay = "RNA", layer = "counts")` rather than deprecated `slot = "counts"`.
6. **Non-Destructive Outputs + Complete Provenance**:
   - Never overwrite source `.rds` files in place; save derived objects to versioned or output subdirectories.
   - Every script exports: structured tables (`.csv`), figures (**both high-DPI `.png` and vector `.pdf`**), key derived `.rds` (when applicable), and an execution log capturing parameters and `sessionInfo()`.

---

## Windows `Rscript` & Local Environment Reliability

Consult [references/r-pitfalls-and-plotting.md](./references/r-pitfalls-and-plotting.md) for quick error lookups.

- **Library Path (`.libPaths`)**: Command-line `Rscript` on Windows sometimes misses the user's RStudio library directory (causing `there is no package called 'Seurat'`). When running on Windows, check `.libPaths()` and prepend the configured user library path via `R_LIBS_USER` or explicit `.libPaths(c(user_lib, .libPaths()))`.
- **UTF-8 & Chinese Paths/Labels**: Prefer ASCII filenames or explicit `encoding = "UTF-8"` / `readr::write_excel_csv()` (UTF-8 BOM) when tables contain Chinese pathway translations so Excel on Windows renders them cleanly.
- **Bioconductor vs CRAN Install Trap**: Packages like `UCell`, `DESeq2`, `scDblFinder`, `Signac`, and `ComplexHeatmap` belong to Bioconductor (`BiocManager::install()`), not `install.packages()`. Never silently install global packages on shared servers without user confirmation.

---

## Publication-Quality Visualization Standards

- **High-Contrast, Bold Typography**: Prefer deeper, colorblind-conscious palettes (saturated enough to print clearly) and bold axis/title/legend typography sized for readability (no microscopic labels).
- **Zero Overlap / Zero Clipping Check**: After exporting `.png` and `.pdf`, visually inspect or verify label bounds (e.g., radial labels on chord diagrams, volcano plot `ggrepel` labels, significance brackets) to ensure 0 overlapping or truncated labels.
- **Exact Data-to-Panel Binding**: Before plotting multi-panel summaries, log the exact source CSV filename and cell/sample count for every panel so a subset table is never accidentally plotted in place of the full population.
- **Dual Vector + Raster Export**: Always write both `.png` (`dpi = 300` or higher) for fast review and `.pdf` (using `cairo_pdf` when Chinese text or Unicode symbols such as `μ`, `²`, `−` appear) for manuscript assembly.

---

## Pre-Delivery Static Self-Audit

Run the bundled lightweight auditor [scripts/r_script_audit.py](./scripts/r_script_audit.py) on any R script before handing it over:

```bash
python scripts/r_script_audit.py /path/to/analysis.R
```

It flags:
- Unqualified `select(`, `filter(`, `rename(`, `slice(` calls prone to Bioconductor masking.
- Suspicious single-bracket dynamic column assignments (`obj[col_var] <-`).
- Missing `set.seed(...)` when stochastic routines (`RunUMAP`, `FindClusters`, `sample`, `scDblFinder`, `DoubletFinder`) are used.
- Deprecated Seurat v4 `slot =` arguments alongside Seurat v5 workflows.
- Hardcoded personal absolute paths (`C:/Users/...`, `/home/...`) when preparing shareable scripts.

---

## Codebase-Driven RDS Handoff Documentation

When summarizing an analysis project's pipeline lineage and derived `.rds` objects for handoff:
- Infer input/output paths, assays, cluster columns, and derived metadata columns directly from the ordered scripts when raw `.rds` files are offline or too large to reload.
- Record every script's exact **inputs -> key transformations/filters -> outputs**.
- If the researcher maintains a manual semantic dependency graph linking analysis stages (e.g., "Script 2 subsets `res=1.0` clusters `C2+C3` from Script 1"), **preserve human-authored links and never silently overwrite them**.
