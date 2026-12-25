# R Bioinformatics Pitfalls & Publication Plotting Reference

## 1. High-Frequency R / Bioconductor / Seurat v5 Pitfalls

| Symptom | Root Cause | Clean Fix |
| :--- | :--- | :--- |
| `unused argument (avg_log2FC > 0.25)` in `filter()` | `stats::filter` or `AnnotationDbi` masked `dplyr::filter` | Always call `dplyr::filter(...)` and `dplyr::select(...)`. |
| `Error: Can't select columns that don't exist` | Assumed metadata column name without inspecting RDS | Run `colnames(obj@meta.data)` check upfront and fail with explicit missing-column list. |
| `package 'UCell' is not available for this version of R` | Calling `install.packages()` for a Bioconductor package | Install via `BiocManager::install("UCell")` (or verify R/Bioc release compatibility). |
| `Layers` error in Seurat v5 `FindMarkers` or `AggregateExpression` | Multi-sample counts split across `counts.sample1`, `counts.sample2` | Run `obj[["RNA"]] <- SeuratObject::JoinLayers(obj[["RNA"]])`. |
| Dynamic metadata column breaks or writes a list | Single-bracket `obj[col] <- v` instead of double-bracket | Always use `obj[[col]] <- v` and audit all dynamic column assignments. |
| Windows `Rscript` cannot find packages installed in RStudio | CLI `Rscript` doesn't load user's win-library path | Set `R_LIBS_USER` or explicitly prepend the library path via `.libPaths()`. |
| Garbled Chinese characters in PDF or CSV | Default `pdf()` device lacks CJK glyphs; Excel reads UTF-8 without BOM poorly | Use `grDevices::cairo_pdf()` for PDFs with CJK/Unicode; use `readr::write_excel_csv()` (UTF-8 BOM) for CSVs opened in Excel. |

## 2. Publication-Ready Export Checklist

- **Resolution & Formats**: Export both `PNG` (`dpi = 300–600`, white background `bg = "white"`) and vector `PDF` (`cairo_pdf` when CJK/Unicode symbols appear).
- **Readability Floors**:
  - Multi-panel / presentation figures: keep body/axis/legend fonts large and bold (`>= 12–14 pt` for print panels; `>= 24–26 pt` for dense wall/poster/slide networks).
  - Use higher-contrast palettes with strong saturation so light shades do not wash out on projectors or monochrome printouts.
- **Visual QA Before Finishing**:
  - 0 overlapping text labels (`ggrepel::geom_text_repel` or radial layout tuning).
  - 0 clipped titles, legends, or outer ticks (adjust `plot.margin` and canvas dimensions).
  - Exact statistical annotations (`p`, `FDR`, `n` per group, and whether `cell-level` or `sample-level`) match exported CSV tables to the last digit.
