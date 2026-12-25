# Trajectory Inference, RNA Velocity & Cell Communication Pitfalls

## 1. `velocyto` + `scVelo` Cluster & API Pitfalls

### Shared-Server I/O & Memory Protection (`samtools sort`)
- Default `velocyto` calls `samtools sort` with high memory per thread if unconstrained, saturating shared-node disk I/O and RAM.
- Always pass bounded `--samtools-threads` and `--samtools-memory` (e.g., `2–4` threads, `4000`–`8000` MB per thread, keeping total RSS well within node limits).
- Verify `.bam` integrity (`samtools quickcheck`) before launching `velocyto`; broken/truncated downloads from ENA/SRA silently produce empty directories without `.loom` outputs.
- Track progress strictly by verified `.loom` files with non-zero spliced/unspliced counts, never by folder count.

### `scVelo >= 0.3.4` Preprocessing Compatibility Pattern
```python
import scanpy as sc
import scvelo as scv

# Safe cross-version preprocessing when filter_and_normalize(n_top_genes=...) fails
scv.pp.filter_genes(adata, min_shared_counts=20)
scv.pp.normalize_per_cell(adata)
sc.pp.log1p(adata)
sc.pp.highly_variable_genes(adata, n_top_genes=2000, subset=True)
scv.pp.moments(adata, n_pcs=30, n_neighbors=30)
```

### Column-Collision Trap in Velocity Direction Summaries
- Exporting Seurat metadata that already contains `UMAP_1` / `UMAP_2` and then merging `adata.obsm["X_umap"]` into `adata.obs` causes duplicate column names. Drop or rename existing UMAP columns before computing vector-field summaries.

## 2. Trajectory Validation Checklist

| Pitfall | How to Catch It | How to Fix / Report |
| :--- | :--- | :--- |
| Disconnected UMAP island | Monocle3 draws separate partition with no path to target state | Inspect island markers/QC/sample ID; remove non-lineage contaminants or doublets before refitting. |
| Arbitrary root choice | Flipping root inverts pseudotime conclusions | Ground root in biology (e.g., circulating monocyte / naïve stem cell) and verify concordance with RNA velocity or CytoTRACE. |
| UMAP-only artifact | Branch disappears in PCA-space Slingshot | Run Slingshot on top PCs / Harmony embedding as well as UMAP; report agreement. |
| Pure velocity-only over-relabeling | Global scVelo root drift wipes out small canonical populations | Anchor known states with canonical markers; use velocity fate entropy specifically to characterize transitional/bifurcation zones, keeping `Uncertain` explicitly. |

## 3. CellChat & NicheNet Audit Checklist

- **Ambient RNA / Phagocytosis Confounder**: Before claiming "Cell A secretes Ligand X to Cell B", check whether Cell B carries broad ambient transcripts from Cell A (e.g., erythroid/platelet/neutrophil bleed) or doublet signatures.
- **CellChat Circle Plot Legend Trap**: Check the exact vector passed to `vertex.weight` in `netVisual_circle()` — explicitly annotate in the caption whether circle size represents **cell count**, **outgoing link count**, or **summed interaction weight**.
- **NicheNet Background & Cutoff Transparency**: Log receiver background gene count, expressed fraction threshold, and whether receptor expression changes in disease vs control (not just baseline presence).
- **Spatial Barcode Integrity**: Confirm 100% barcode alignment between `tissue_positions` coordinates and expression matrix columns before computing spatial co-expression or COMMOT optimal transport.
