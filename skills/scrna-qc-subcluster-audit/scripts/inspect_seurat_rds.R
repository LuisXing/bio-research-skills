#!/usr/bin/env Rscript
# 只读探查 Seurat RDS 对象的结构、Assay/Layer、Metadata 字段与样本×聚类分布
# Read-only inspection of a Seurat RDS object: assays, layers, metadata schema, and sample-by-cluster counts.

suppressPackageStartupMessages({
  library(Seurat)
  library(SeuratObject)
})

parse_args <- function(args) {
  out <- list(rds = NULL, out = "rds_inspect_out", sample_col = NULL, cluster_col = NULL)
  i <- 1
  while (i <= length(args)) {
    flag <- args[[i]]
    if (flag %in% c("--rds", "--out", "--sample-col", "--cluster-col") && i < length(args)) {
      key <- gsub("^--", "", flag)
      key <- gsub("-", "_", key)
      out[[key]] <- args[[i + 1]]
      i <- i + 2
    } else {
      stop("Unknown or incomplete argument: ", flag)
    }
  }
  if (is.null(out$rds)) {
    stop("Usage: Rscript inspect_seurat_rds.R --rds <path.rds> [--out <dir>] [--sample-col <col>] [--cluster-col <col>]")
  }
  out
}

cfg <- parse_args(commandArgs(trailingOnly = TRUE))
if (!file.exists(cfg$rds)) stop("RDS file not found: ", cfg$rds)
dir.create(cfg$out, recursive = TRUE, showWarnings = FALSE)

obj <- readRDS(cfg$rds)
if (!inherits(obj, "Seurat")) {
  stop("Input RDS is class ", paste(class(obj), collapse = ", "), ", expected a Seurat object.")
}

lines <- c(
  paste0("File: ", normalizePath(cfg$rds, winslash = "/")),
  paste0("SeuratObject version (runtime): ", as.character(packageVersion("SeuratObject"))),
  paste0("Object version: ", as.character(Version(obj))),
  paste0("Dimensions (features x cells): ", nrow(obj), " x ", ncol(obj)),
  paste0("DefaultAssay: ", DefaultAssay(obj)),
  paste0("Assays: ", paste(Assays(obj), collapse = ", ")),
  paste0("Reductions: ", paste(Reductions(obj), collapse = ", ")),
  paste0("Graphs: ", paste(Graphs(obj), collapse = ", ")),
  ""
)

for (a in Assays(obj)) {
  assay_obj <- obj[[a]]
  cls <- paste(class(assay_obj), collapse = "/")
  layer_names <- tryCatch(Layers(assay_obj), error = function(e) character(0))
  lines <- c(
    lines,
    paste0("[Assay: ", a, "] class=", cls, " dim=", nrow(assay_obj), "x", ncol(assay_obj)),
    paste0("  Layers (", length(layer_names), "): ", paste(layer_names, collapse = ", "))
  )
}

md <- obj@meta.data
schema <- data.frame(
  column = colnames(md),
  class = vapply(md, function(x) paste(class(x), collapse = "/"), character(1)),
  n_unique = vapply(md, function(x) length(unique(x)), integer(1)),
  n_na = vapply(md, function(x) sum(is.na(x)), integer(1)),
  example_values = vapply(md, function(x) {
    vals <- unique(as.character(x[!is.na(x)]))
    paste(head(vals, 5), collapse = " | ")
  }, character(1)),
  stringsAsFactors = FALSE
)
write.table(schema, file.path(cfg$out, "metadata_schema.tsv"), sep = "\t", quote = FALSE, row.names = FALSE)

# Summarize candidate QC columns
qc_candidates <- grep("nCount|nFeature|percent|mito|ribo|hb|doublet|scDbl|soup", colnames(md), ignore.case = TRUE, value = TRUE)
lines <- c(lines, "", "=== Candidate QC Columns ===")
if (length(qc_candidates) == 0) {
  lines <- c(lines, "  (none detected)")
} else {
  for (col in qc_candidates) {
    v <- md[[col]]
    if (is.numeric(v)) {
      qs <- quantile(v, probs = c(0, 0.05, 0.5, 0.95, 1), na.rm = TRUE)
      lines <- c(lines, sprintf("  %s: min=%.3f p05=%.3f med=%.3f p95=%.3f max=%.3f", col, qs[1], qs[2], qs[3], qs[4], qs[5]))
    } else {
      tb <- sort(table(v, useNA = "ifany"), decreasing = TRUE)
      top_str <- paste(paste0(names(head(tb, 6)), "=", as.integer(head(tb, 6))), collapse = ", ")
      lines <- c(lines, sprintf("  %s: %s", col, top_str))
    }
  }
}

# Summarize resolution / cluster columns
res_cols <- grep("snn_res|cluster|celltype|cell_type|annot", colnames(md), ignore.case = TRUE, value = TRUE)
lines <- c(lines, "", "=== Candidate Cluster / Annotation Columns ===")
for (col in res_cols) {
  lines <- c(lines, sprintf("  %s: %d unique levels", col, length(unique(md[[col]]))))
}

# Detect sample & cluster columns for contingency & donor-dominance check
sample_col <- cfg$sample_col
if (is.null(sample_col)) {
  cand <- intersect(c("orig.ident", "sample", "Sample", "sample_id", "donor", "patient"), colnames(md))
  if (length(cand) > 0) sample_col <- cand[[1]]
}
cluster_col <- cfg$cluster_col
if (is.null(cluster_col)) {
  cand <- intersect(c("seurat_clusters", res_cols), colnames(md))
  if (length(cand) > 0) cluster_col <- cand[[1]]
}

if (!is.null(sample_col) && sample_col %in% colnames(md) && !is.null(cluster_col) && cluster_col %in% colnames(md)) {
  tab <- as.data.frame.matrix(table(md[[cluster_col]], md[[sample_col]], useNA = "ifany"))
  tab_out <- cbind(cluster = rownames(tab), tab)
  row_totals <- rowSums(tab)
  max_share <- ifelse(row_totals > 0, apply(tab, 1, max) / row_totals, NA_real_)
  top_sample <- colnames(tab)[apply(tab, 1, which.max)]
  tab_out$total_cells <- row_totals
  tab_out$top_sample <- top_sample
  tab_out$top_sample_pct <- round(100 * max_share, 2)
  write.csv(tab_out, file.path(cfg$out, "sample_by_cluster.csv"), row.names = FALSE)

  lines <- c(
    lines,
    "",
    paste0("=== Donor Dominance Check (", cluster_col, " x ", sample_col, ") ==="),
    paste0("  Clusters with single sample > 50%: ", sum(max_share > 0.50, na.rm = TRUE), " / ", nrow(tab))
  )
}

writeLines(lines, file.path(cfg$out, "RDS_structure.txt"))
writeLines(capture.output(sessionInfo()), file.path(cfg$out, "sessionInfo.txt"))
cat(paste(lines, collapse = "\n"), "\n")
cat("\nSaved inspection outputs to:", normalizePath(cfg$out, winslash = "/"), "\n")
