# ToMergeAI â€” Genealogy Merge, Loop Visualizer & Kinship Analyzer

A lightweight Python (`pypdf`, `pillow`) + Graphviz (`dot`) Python + Graphviz + PowerShell pipeline that merges Geni GEDCOM exports, descendant PDFs, and curated bridge files (`inputs/ann_diamond_bridge.ged`) into `merged_geni_master.ged`, then generates generational trees, dual-relationship loop SVGs, 4-corner cousin diamond diagrams, first-cousin wedding dossiers, and degrees-of-separation statistics.

## Quick Start

```powershell
.\run_all.ps1 -MainPerson "David Scott Chesler"
```

## Key Scripts & Outputs

| Script | Output | Description |
|---|---|---|
| `step1_merge_geni.py` / `step1b_import_pdfs.py` / `step1c_link_bridges.py` | `merged_geni_master.ged` | Merges Geni GEDCOMs, descendant PDFs, and `inputs/ann_diamond_bridge.ged` with bidirectional `FAMC`/`FAMS` repair. |
| `step3_build_svg.py` | `family_tree_generational.svg` | Builds the full generational Graphviz SVG anchored on the main person's oldest sibling. |
| `step4_dual_relations.py` | `dual_relationships_report.txt` | Detects double/sesqui cousins, bloodline cousin marriages, close loops (`<= 2` gen span), and pedigree collapse. |
| `step5_highlight_loops.py` + `curve_svg_arcs.py` | `rhoda_armand_top3_loops.svg`, `ann_diamond.svg` | Highlights selected loops with straight port-offset parent-child lines and curved Bezier sibling (upward) & spouse (downward) arcs. |
| `find_diamonds.py` + `draw_diamonds.py` | `diamond_1.svg` | Scans for 8-spouse, 4-corner mutual-cousin diamonds and renders a rotated 45Â° SVG with counter-rotated horizontal labels. |
| `step5b_cousin_weddings.py` | `cousin_weddings_dossier.txt` | Audits all first-cousin marriages with wedding dates/places, submitters, fallback birth/death places, and Geni profile URLs. |
| `step2b_degree_counts.py` | `degrees_of_separation.txt` | Computes BFS reachability counts by degree from `MainPerson` across 3 models: **Civil/Consanguinity** (blood-only, parent/child=1, sibling=2), **All Relatives & In-Laws** (spouse=1, sibling=2), and **Shortest Graph Hops** (parent/child=1, sibling=1, spouse=1). |

## Specifications
See `specs/001-genealogy-loops-and-diamond/` for SpecKit feature specifications (`spec.md`), architecture (`plan.md`), and task tracking (`tasks.md`).


---

## Appendix: How the Algorithms Work (`ALGORITHMS.md`)
For a script-by-script technical breakdown of the graph algorithms, BFS/DFS traversals, multi-pass deduplication rules, PDF coordinate/hyperlink matching, Tarjan biconnected cycle detection, and SVG Bezier arc geometry used across this pipeline, see **[`ALGORITHMS.md`](ALGORITHMS.md)**.
