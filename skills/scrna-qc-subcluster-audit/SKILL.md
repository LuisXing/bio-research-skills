---
name: scrna-qc-subcluster-audit
description: >-
  End-to-end single-cell and single-nucleus RNA-seq (scRNA-seq / snRNA-seq) analysis and audit
  workflow for Seurat objects: read-only RDS schema inspection, ambient RNA and doublet QC
  (SoupX, CellBender, scuttle, scDblFinder), mixed/contaminated cluster purification,
  literature-grounded structured cell annotation, and strict separation of cell-level vs
  sample-level (pseudobulk DESeq2) differential evidence. Use whenever inspecting a Seurat RDS,
  designing QC or reclustering, checking cluster purity, annotating cell states, or comparing
  gene expression across experimental groups in single-cell datasets.
---

# Single-Cell / Single-Nucleus QC, Subclustering & Statistical Audit

A rigorous, audit-first workflow for scRNA-seq / snRNA-seq analysis in R (Seurat v4/v5) and Python. Designed to eliminate silent assumptions, mixed-cluster misannotation, and pseudoreplication inflation.

## Core Principles

1. **Inspect before assuming**: Never guess assay names, layer layout, sample ID columns, grouping labels, or whether upstream QC was already applied. Run a read-only structure probe first.
2. **Never fabricate parameters or thresholds**: If QC cutoffs, sample exclusion rules, pairing/batch design, or target resolution lack data evidence or explicit confirmation, pause and present candidate options with metrics before modifying the object.
3. **Separate cell-level from sample-level evidence**: Cell-level tests treat each cell as independent and inflate significance when one donor dominates a cluster. Biological inference requires sample-level (pseudobulk `DESeq2` or sample-proportion) evidence whenever `n >= 3` biological replicates per group exist; when cell-level and sample-level disagree, report both side by side and anchor primary claims on sample-level evidence.
4. **Never label contaminated or mixed clusters as pure lineages**: If a subcluster co-expresses strong markers of a second lineage (e.g., neutrophils inside a hepatocyte cluster, erythrocytes/platelets in epithelial or PBMC clusters), purify it using explicit multi-axis score/marker thresholds or label it explicitly as mixed/contaminated.

---

## Workflow

### Step 1: Read-Only RDS Structure & Upstream-QC Probe

Before writing any downstream analysis code, run [scripts/inspect_seurat_rds.R](./scripts/inspect_seurat_rds.R) on the input `.rds`:

```bash
Rscript scripts/inspect_seurat_rds.R --rds /path/to/object.rds --out /path/to/inspect_out
```

Verify and report:
- Seurat version, `Assay` vs `Assay5`, active assay, and whether `counts` / `data` layers are split across samples (in Seurat v5, run `JoinLayers()` before bulk extraction or cross-sample operations).
- Exact `meta.data` columns, types, example values, and all existing clustering resolution columns (`*_snn_res.*`, `seurat_clusters`).
- Upstream QC indicators: distributions of `nFeature_RNA`, `nCount_RNA`, `percent.mt`, `percent.rb`, `percent.hb`, and doublet flags. Never run redundant blind QC without first confirming whether the object is raw or already QC-filtered.
- Sample-by-cluster contingency table: flag **donor dominance** immediately (e.g., if a single sample contributes >50% of cells in a target group or subcluster).

### Step 2: Ambient RNA, Adaptive QC & Doublet Removal

Consult [references/qc-and-statistics-checklist.md](./references/qc-and-statistics-checklist.md) for detailed cutoffs and verification checks.

1. **Ambient RNA removal**:
   - Prefer **SoupX** (fast, R-native, works with raw + filtered 10x matrices) or **CellBender** (GPU-accelerated deep generative removal; when evaluating CellBender, sweep multiple FPRs such as `0.05`, `0.10`, `0.20` and inspect marker retention vs hemoglobin/ambient depletion before picking one).
   - For snRNA-seq, do not apply standard scRNA-seq cytoplasmic mitochondrial cutoffs blindly; expect lower `percent.mt` and check intronic/unspliced enrichment.
2. **Adaptive per-sample QC**:
   - Use sample-aware adaptive bounds (`scuttle::isOutlier` MAD-based thresholds) combined with biologically sensible hard floors/ceilings, rather than one arbitrary global cutoff across heterogeneous samples.
   - Export **before vs after QC** violin plots and a per-sample retention table (initial cells, removed by each criterion, retained cells).
3. **Doublet removal**:
   - Run **scDblFinder** (preferred for speed and sample-aware modeling) or **DoubletFinder** strictly **per capture/sample**, never pooled across batches.
   - Always inspect whether putative doublets cluster into a real transitional state before dropping them.

### Step 3: Reclustering, Purity Audit & Contamination Purification

When subsetting a major lineage (e.g., hepatocytes, intestinal epithelium, myeloid cells, plasma cells):

1. Check whether cells require fresh `FindVariableFeatures -> ScaleData -> RunPCA -> Harmony/Integration -> FindNeighbors -> FindClusters` or whether removing one clearly aberrant cluster without full reclustering is cleaner. Explain the tradeoff and confirm with the user.
2. Sweep multiple resolutions (e.g., `0.1, 0.2, 0.3, 0.5, 0.8`) and evaluate:
   - Cluster sizes and per-sample cell counts.
   - Canonical marker specificity vs lineage-contamination signatures (erythroid `Hba/Hbb/Alas2/Gypa`, neutrophil `S100a8/S100a9/Csf3r/Ly6g`, platelet `Pf4/Ppbp/Itga2b`, ambient stress/dissociation genes).
3. **Mixed-cluster purification rule**:
   - Never assign an entire mixed cluster to a clean biological subtype.
   - If recovering true target cells from a mixed cluster, require **positive target lineage score + subtype marker score + negative contaminant score**, document exact cutoffs and cell retention counts before/after purification, and run a sensitivity analysis excluding the mixed cluster entirely.

### Step 4: Literature-Grounded Structured Annotation

Avoid dumping bare cluster-to-label strings. For every cluster, produce a structured annotation record (CSV + human-readable report) containing:
- `cluster_id`, `n_cells`, `donor_dominance_pct`
- `major_lineage`, `cell_type`, `subtype`, `cell_state` (e.g., cycling, IFN-high, stressed, activated, quiescent)
- `supporting_markers` (top specific markers with `avg_log2FC`, `pct.1`, `pct.2`)
- `counter_evidence_or_confounders` (why it is not the closest competing cell type, e.g., stem cell vs transit-amplifying cell; resident vs monocyte-derived macrophage)
- `confidence` (`High` / `Medium` / `Low / Uncertain`) and `verification_advice`
- `reference_citation` (real verified paper DOI/PMID or tissue atlas backing the marker panel)

### Step 5: Differential Expression & Compositional Testing (Two-Tier Contract)

Always evaluate and present **both** statistical tiers clearly:

1. **Primary Tier — Sample-Level (Biological Replicates)**:
   - **Pseudobulk DE**: Aggregate raw `counts` (integers from `counts` layer, after `JoinLayers()`) per `(sample, cell_type)`. Filter samples with too few cells in that cell type (document minimum cell count threshold, e.g., `>= 20` cells/sample) and filter low-count genes before running official `DESeq2` (with explicit design formula confirming whether samples are independent or paired, and whether batch covariates apply).
   - **Compositional shift**: Compute per-sample proportions (or `propeller` / `sccomp` / exact permutation test when `n` is small) rather than pooling all cells into a single chi-square table.
   - If a group has `< 3` qualified biological replicates or only `1 vs 1` donors, **explicitly flag that sample-level inference cannot separate condition effect from donor/batch effect**.
2. **Secondary Tier — Cell-Level (Exploratory)**:
   - Run `FindMarkers` (Wilcoxon / MAST with `latent.vars = sample` where appropriate) and report `avg_log2FC`, `pct.1`, `pct.2`, `p_val`, `p_val_adj`.
   - Always label cell-level significance as **exploratory / cell-level** when pseudobulk is underpowered or non-significant.

---

## Required Deliverables & Verification

Every completed run should leave behind a clean, self-contained output directory:
- `00_inspect/`: `RDS_structure.txt`, `metadata_schema.tsv`, `sample_by_cluster.csv`
- `01_objects/`: updated `.rds` (never overwrite the original input RDS in place)
- `02_tables/`: QC summary, cluster markers, structured annotation table, **both** sample-level (`DESeq2` pseudobulk) and cell-level DE tables
- `03_figures/`: before/after QC violins, UMAP/DotPlot/FeaturePlot exported in both high-DPI `.png` and vector `.pdf`
- `04_logs/`: full execution log with `sessionInfo()`, exact filter thresholds, and parameter summary

Verify before finishing:
- Re-read the saved `.rds` to confirm cell count, gene count, and metadata columns match the summary tables.
- Confirm every number quoted in prose matches the exported CSV files.
