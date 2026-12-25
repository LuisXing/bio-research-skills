---
name: cell-comm-trajectory-verify
description: >-
  Multi-method single-cell trajectory inference (Monocle2, Monocle3, Slingshot), RNA velocity
  (velocyto + scVelo) with marker-anchored fate validation, and cell-cell communication audit
  (NicheNet, CellChat, spatial communication). Use when inferring lineage branch points,
  running velocyto/scVelo on Linux clusters, defending subtype boundaries against reviewer
  "over-clustering" critiques, or auditing ligand-receptor interactions for ambient RNA or
  visual-encoding pitfalls.
---

# Trajectory Inference, RNA Velocity & Cell-Cell Communication Verification

A multi-method cross-validation workflow for single-cell developmental trajectories, RNA velocity, and cell-cell communication — built to withstand peer review and prevent pipeline artifacts from being over-interpreted as biology.

## Core Principles

1. **No single trajectory tool proves a biological branch point**: Always triangulate topology across independent algorithms (e.g., **Monocle3** principal graph + **Slingshot** minimum spanning tree / smooth curves + **Monocle2** DDRTree when appropriate + **RNA velocity / scVelo** directional vector field).
2. **Never use pure RNA velocity alone for global cell-type annotation**: Global scVelo root/source inference is often unstable across multi-sample captures. Prefer a **`marker-anchor + velocity-fate`** strategy and explicitly retain an **`Uncertain / Transitional`** label instead of forcing ambiguous cells into terminal fates.
3. **Never force biology to match a preconceived branch point**: If multiple methods fail to place a hypothesized state at a bifurcation point, report the discrepancy honestly, inspect disconnected UMAP islands or misannotated subpopulations, and adjust only via biologically grounded, documented criteria.
4. **Verify true artifacts, not directory existence**: In `velocyto` pipelines, count only verified non-empty `.loom` files — never treat output folders or partial BAM downloads as completed samples.

---

## Workflow A: Multi-Method Trajectory & RNA Velocity

Consult [references/trajectory-and-comm-pitfalls.md](./references/trajectory-and-comm-pitfalls.md) for scVelo API compatibility and cluster-resource safeguards.

### Step 1: Subpopulation Readiness & Outlier Audit

Before fitting trajectories:
- Verify the subset contains only the relevant lineage (remove unrelated contaminant clusters that create detached UMAP islands and broken principal graphs).
- Check whether every expected subpopulation (e.g., resident, recruited inflammatory, transitional/branch, terminal effector) has reproducible sample representation and clear marker anchors.
- Inspect whether any "isolated blob" on the trajectory UMAP is a technical artifact (doublets, high-mito stressed cells, ambient bleed, or single-donor batch island).

### Step 2: Cross-Method Pseudotime (Monocle3 / Slingshot / Monocle2)

1. Document the exact **root/origin biological rationale** before running pseudotime (test root sensitivity: show what happens if a wrong root is supplied).
2. Run at least **two** orthogonal trajectory estimators:
   - **Monocle3**: check partition connectivity (`use_partition`), graph pruning, and whether trajectories actually connect all target states.
   - **Slingshot**: supply both PCA and UMAP embeddings to check whether 2D UMAP distortion created a false branch.
   - **Monocle2** (optional DDRTree check for classic bifurcation confirmation on manageable cell counts).
3. Map **per-sample / per-condition composition** along pseudotime to verify the trajectory is not purely a batch gradient.

### Step 3: RNA Velocity (`velocyto` -> `scVelo`) Engineering & Validation

1. **Cluster Resource Guard (`samtools sort`)**:
   - `velocyto` invokes `samtools sort`, which can silently consume huge RAM + disk I/O (e.g., `-@ 3 -m 30000M` ≈ 90+ GB RSS). Explicitly cap threads and memory per thread (`-m 4G` to `-m 8G` on shared nodes) and check server load.
   - If a long `velocyto` / `samtools sort` job must pause for cluster courtesy, send **`SIGSTOP`** to freeze progress safely (and `SIGCONT` to resume) rather than `SIGKILL` discarding hours of sorting work — note that `SIGSTOP` frees CPU/I/O immediately while retaining RSS until resumed or terminated.
2. **Strict Completion Accounting**:
   - Count completed captures strictly by valid, readable `.loom` files (verifying spliced/unspliced layers and barcode overlap with the Seurat object), never by folder count.
3. **`scVelo >= 0.3.4` Preprocessing Compatibility**:
   - Newer `scVelo` versions may fail on legacy `scv.pp.filter_and_normalize(..., n_top_genes=...)`. Fall back cleanly to explicit `scv.pp.filter_genes` -> `scv.pp.normalize_per_cell` -> `sc.pp.log1p` / `sc.pp.highly_variable_genes` -> `scv.pp.moments`.
   - Before computing embedding/direction summaries, deduplicate any pre-existing `UMAP_1`/`UMAP_2` columns in `adata.obs` to avoid merge/column-collision crashes.
4. **Marker-Anchor + Velocity Fate Classification**:
   - Anchor canonical lineage endpoints with literature-backed markers; identify putative branch/bifurcation cells via **high fate entropy + balanced transition probabilities** toward divergent terminal states; leave indeterminate trunk cells labeled `Uncertain`.
   - Visually inspect both the streamline/arrow plot and per-cluster fate-probability tables to confirm visual and quantitative agreement.

### Step 4: Reviewer-Proof "Continuum vs Distinct States" Evidence Package

When defending closely related states (e.g., inflammatory recruited cells vs transitional branch cells vs terminal lipid/fibrotic effector cells) against "you just over-clustered a continuum":
1. **Marker anchor uniqueness**: mutually distinct signature modules (not just one shared marker).
2. **Pairwise DE & pathway separation**: distinct biological programs (e.g., recruitment/chemokine vs lipid handling vs tissue residency).
3. **Directional fate / pseudotime separation**: independent velocity fate probabilities or transition entropy peaking at the proposed branch state.
4. **Parameter sensitivity**: compare at least two resolution/threshold schemes (primary `Scheme A` vs conservative `Scheme B`) and document honestly where continuity remains.

---

## Workflow B: Cell-Cell Communication Audit (NicheNet / CellChat / Spatial)

1. **Distinguish True Signaling from Ambient RNA / Cross-Lineage Contamination**:
   - Especially when analyzing fragile or sticky cell types (platelets, neutrophils, erythrocytes, hepatocytes), verify that predicted ligands are genuinely expressed in the sender cell and not ambient mRNA bleed into receiver cells, or cell-cell doublets/phagocytosis artifacts.
2. **CellChat Visual Encoding Check**:
   - Verify what **node size** actually encodes in `netVisual_circle` / interaction plots (cell-group count vs outgoing interaction count vs interaction weight) and label it explicitly in figure captions so readers never misread node size as cell abundance.
3. **NicheNet Sender-Receiver Discipline**:
   - Document exact background gene set (all expressed genes in receiver cells), expressed ligand/receptor fraction cutoffs (e.g., `>= 10%` of cells), and target gene set definition (DEGs of receiver in disease vs control).
   - Prioritize ligand-receptor pairs supported by **both** high ligand activity (AUPR/Pearson) and coherent downstream target gene shifts in the receiver population.
4. **Spatial Communication (`stLearn` / `COMMOT` / Spatial CellChat)**:
   - Run a **barcode alignment check** between spatial coordinates and expression matrix before running spatial ligand-receptor scores.
   - Distinguish "where the interaction score is high" from "where permutation p-value is statistically significant" side by side.

---

## Deliverables & Verification

- Save cross-method comparison tables (Monocle3 / Slingshot / scVelo concordance), parameter-sensitivity outputs, and high-resolution `.png` + vector `.pdf` figures.
- Write a concise `INTERPRETATION_AND_LIMITATIONS.md` summarizing which transitions are robustly supported and what cannot be over-claimed.
