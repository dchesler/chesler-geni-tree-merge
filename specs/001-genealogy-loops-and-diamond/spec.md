# Feature Specification: Genealogy Loop Visualizer, Diamond Finder & Degree Analyzer

**Feature Branch**: `001-genealogy-loops-and-diamond`  
**Created**: 2026-12-09  
**Status**: Proof of Concept (POC)  
**Input**: Multi-export Geni GEDCOM files + curated bridge GEDCOM (`inputs/ann_diamond_bridge.ged`)

## User Scenarios & Testing

### User Story 1 - Curated Bridge Data & Master GEDCOM Merge (Priority: P1)
Merge curated obituary URLs, dates, maiden names (`Corcoran`, `Archetti`, `Higgins`, `Carroll`), inline nicknames (`Betty`, `Buddy`, `Billy Boy`, `Little Peggy`), and placeholder child nodes from `inputs/ann_diamond_bridge.ged` into `merged_geni_master.ged` via `.\run_all.ps1`.

### User Story 2 - Loop Highlighting with Curved Sibling/Spouse Arcs (Priority: P2)
Render multi-loop generational trees (`step5_highlight_loops.py` + `dot -Tsvg`) using `splines=line` with directional port offsets (`:sw/:s/:se`) for straight parallel parent-child edges, and post-process `sib_*` (upward) and `sp_*` (downward) edges into quadratic Bezier curves (`curve_svg_arcs.py`).

### User Story 3 - Automated 4-Corner Cousin Diamond Finder & Rotated SVG Renderer (Priority: P3 - POC)
Scan `merged_geni_master.ged` (`find_diamonds.py`) for canonical 8-spouse, 4-corner mutual-cousin diamonds (`Diamond #1: Gorman/Corcoran <-> Anthony/Archetti <-> Joy/Higgins <-> Gillespie/Carroll`) and render `diamond_1.svg` (`draw_diamonds.py`) as a 45° rotated diagram with -45° counter-rotated horizontal labels.

### User Story 4 - First-Cousin Wedding Dossier & Degrees of Separation Counts (Priority: P4)
Generate `cousin_weddings_dossier.txt` (`cousin_weddings_dossier.py`) detailing all first-cousin marriages (wedding dates/places, submitters, timestamps, fallback birth/death places, and Geni profile URLs) and compute full-tree reachability tables in `degrees_of_separation.txt` (`degree_counts.py`) across Civil/Consanguinity (blood-only, sibling=2), Social/In-Law (spouse=1, sibling=2), and Shortest Graph Hops (sibling=1, spouse=1).

## Functional Requirements
- **FR-001**: Preserve curated obituary URLs (`1 NOTE`), dates, maiden names, and `[Child of Richard & Catherine] /Gillespie/` in `inputs/ann_diamond_bridge.ged`.
- **FR-002**: Emit `splines=line`, port offsets, and `sib_`/`sp_` XML `id` tags in `step5_highlight_loops.py`.
- **FR-003**: Rewrite `sib_*` and `sp_*` SVG paths into quadratic Bezier curves (`Q`) and center labels at the curve apex in `curve_svg_arcs.py`.
- **FR-004**: Detect canonical 4-cycles `(G1, G2, G3, G4)` of grandparent families with 8 distinct spouses and inward children in `find_diamonds.py`.
- **FR-005**: Render `diamond_<N>.svg` with 45° rotated brackets, horizontal labels, inline nicknames, and outer sibling ticks in `draw_diamonds.py`.
- **FR-006**: Generate `cousin_weddings_dossier.txt` and `degrees_of_separation.txt` automatically on every `run_all.ps1` execution.
