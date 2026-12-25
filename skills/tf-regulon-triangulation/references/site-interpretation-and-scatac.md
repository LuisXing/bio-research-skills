# Site Annotation, scATAC-seq Integration & Causal Evidence Discipline

## 1. Genomic Coordinates & Site Display Rules

- Internal coordinates are **0-based half-open** (`[start, end)`); genomic sequences are always fetched on the `+` strand.
- On `+`-strand FASTA display, a hit's 1-based local interval is `[hitStart - regionStart + 1, hitEnd - regionStart]`.
- On reverse-complement (`-`-strand gene orientation) display, transform to `[regionEnd - hitEnd + 1, regionEnd - hitStart]` and flip the displayed motif strand sign.
- **TSS position (0-based)**: `txStart` on `+` strand; `txEnd - 1` on `-` strand. Signed gene-oriented distance is `x - TSS` (`+` strand) or `TSS - x` (`-` strand), so downstream is positive on both strands. Never mix BED coordinates, 1-based web coordinates, and TSS distances in the same table without explicit column labels.
- Display dispersed cCREs as a genomic overview plus local sequence panels; never stitch non-contiguous intervals into a fake continuous promoter.

## 2. ChIP-qPCR Candidate Region Design

- Center candidate amplicons (~150–200 bp) around high-scoring, cCRE-supported, or scATAC-accessible motif hits.
- Label regions as **"candidate validation regions"** until primer specificity (Primer-BLAST), repeat masking, GC content, and secondary-structure checks pass.
- If a single 150–200 bp amplicon spans multiple neighboring motifs, explicitly note that ChIP-qPCR verifies regional occupancy, not single-base motif resolution.

## 3. Signac scATAC-seq Integration Pitfalls

1. **Two-Round CCA Label Transfer**:
   - Avoid transferring fine-grained subcluster labels directly onto an unfiltered whole-tissue ATAC object.
   - Round 1: transfer coarse lineage labels (e.g., Target Lineage vs Other) and filter cells by `prediction.score.max >= 0.60`.
   - Round 2: subset the RNA reference to the target lineage, run fine-label transfer on the isolated ATAC cells, and enforce a stricter confidence cutoff (e.g., `>= 0.75`) before calling DARs.
2. **Connecting Motifs to DARs and Target Genes**:
   - Always export the explicit mapping `DAR_peak -> motif_hit -> nearest/linked_gene` alongside bulk motif enrichment p-values.
   - Check `length(pfm)` after loading JASPAR matrices to ensure no silent species/collection filter dropped expected motifs.
   - When integrating bulk/scRNA DEGs with scATAC proximal peaks and `LinkPeaks`, report counts at every intersection funnel stage (`RNA DEGs`, `ATAC peaks/genes`, `RNA ∩ ATAC`, `RNA ∩ ATAC ∩ LinkPeaks`) and exact fold-change/padj cutoffs.
3. **Bioconductor Namespace & Signac API Drift**:
   - Always qualify `dplyr::filter()` and `dplyr::select()` when `GenomicRanges` / `AnnotationDbi` / `Signac` are loaded.
   - Inspect lifecycle deprecation warnings (e.g., `StringToGRanges` in newer Signac versions) and verify `GRanges` object integrity before downstream motif matching.

## 4. Mechanistic Evidence Discipline

- **Motif != Binding != Causal Regulation**: Sequence match indicates compatibility only; DE indicates mRNA correlation; cCRE/ATAC indicates chromatin accessibility. Intersections prioritize hypotheses — they do not prove physical occupancy or causal control.
- **Paralog ambiguity**: Closely related TF families (e.g., AP-1 `FOS/JUN` dimers, `KLF`, `NFI`, `ETS`) recognize overlapping consensus sequences; splitting compound names (`A::B`) produces candidate mappings, not dimer proof.
- **Direct pathway verification**: If a hypothesis requires a strict direct signaling link (e.g., `Receptor/Channel -> Second Messenger -> TF` without intermediate kinase cascades), audit primary studies by species, cell type, stimulus, and molecular endpoint (expression vs phosphorylation vs nuclear translocation vs DNA binding). If intermediates are required or direct evidence is absent, state that clearly rather than substituting motif predictions.
