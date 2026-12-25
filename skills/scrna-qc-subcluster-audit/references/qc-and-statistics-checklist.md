# scRNA-seq / snRNA-seq QC, Purity & Statistics Checklist

## 1. Upstream QC & Ambient RNA Decision Gates

| Check | Red Flag | Required Action |
| :--- | :--- | :--- |
| Pre-filtered vs raw object | Unknown whether QC was already run | Inspect `min(nFeature_RNA)`, `max(percent.mt)`, and existing metadata flags before setting new filters. |
| Seurat v5 split layers | `Layers(obj[["RNA"]])` shows `counts.sample1`, `counts.sample2`, ... | Call `obj[["RNA"]] <- JoinLayers(obj[["RNA"]])` prior to pseudobulk aggregation or full-matrix export. |
| Ambient RNA / RBC / platelet bleed | `Hba/Hbb`, `Pf4/Ppbp`, or high-abundance tissue transcripts appear broadly across unrelated lineages | Run SoupX or CellBender on raw matrices; for CellBender, compare FPR `0.05 / 0.10 / 0.20` on true marker retention vs background depletion. |
| Doublet calling | Calling doublets across merged object | Split by capture/library first; run `scDblFinder` per capture, then inspect doublet score on UMAP before removal. |
| Erythroid contamination genes | Residual RBC genes distort PCA/clustering | Document exact gene list if excluding RBC clusters or regressing/filtering ambient signatures; never silently drop genes without logging. |

## 2. Mixed / Contaminated Cluster Audit

Before naming any subcluster as a clean cell state or anatomical zone:

1. Check top 20 positive markers (`FindAllMarkers` or `FindMarkers`) **and** check known contaminant lineage panels (neutrophil, erythroid, platelet, epithelial/immune cross-doublet).
2. If a subcluster shows strong dual-lineage signal (e.g., parenchymal markers + myeloid/neutrophil markers):
   - **Do NOT** assign the entire cluster to the target parenchymal state.
   - Option A (Conservative): Label it explicitly as `Mixed_<LineageA>_<LineageB>` and exclude it from primary target-state analyses.
   - Option B (Purified recovery): Retain only cells passing explicit multi-score criteria (e.g., `Target_score > q_low` AND `Subtype_score > q_sub` AND `Contaminant_score < q_max`), report exact pre/post cell counts per sample, and run a sensitivity check with vs without those cells.

## 3. Structured Annotation Schema

Export per-cluster annotation results with at least these columns so reviewers and downstream scripts can verify every label:

- `cluster_id`
- `major_lineage`
- `cell_type`
- `subtype`
- `cell_state` (e.g., `Homeostatic`, `Proliferating`, `IFN-activated`, `Stress/Injury`, `Mixed/Uncertain`)
- `supporting_markers`
- `counter_evidence` (why competing closely related labels were ruled out)
- `confidence` (`High`, `Medium`, `Low`)
- `verification_advice`
- `reference_doi_or_pmid`

## 4. Two-Tier Statistical Reporting Contract

| Scenario | Sample-Level (`DESeq2` Pseudobulk / Per-Sample Proportion) | Cell-Level (`Wilcoxon` / `MAST`) | Honest Conclusion |
| :--- | :--- | :--- | :--- |
| Both significant, same direction | `FDR < 0.05` | `FDR < 0.05` | Strong supported finding. |
| Sample NS, Cell significant, same direction | `FDR >= 0.05` | `FDR < 0.05` | Exploratory cell-level signal; insufficient biological-replicate evidence (check sample size & donor dominance). |
| Opposite directions | e.g., `+0.18 (NS)` | e.g., `-0.98 (FDR < 1e-10)` | **Conflict**: likely driven by one dominant sample or cell-count imbalance. Anchor primary conclusion on sample-level result and inspect per-sample distributions! |
| `n < 3` replicates per group | Underpowered / not valid for dispersion | Calculable | Explicitly state that donor/batch effect cannot be separated from condition effect. |
