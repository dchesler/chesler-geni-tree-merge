# Feature Specification: End-to-End Geni Export Merger, Tree Visualizer & Kinship Analyzer

**Feature Branch**: `001-genealogy-loops-and-diamond`  
**Created**: 2026-12-09  
**Status**: Active / Proof of Concept (POC) for 4-Corner Diamond Renderer  
**Input**: Geni Forest GEDCOM exports (`inputs/export-*.ged`), Geni descendant PDFs (`inputs/*.pdf`), and curated bridge GEDCOMs (`inputs/ann_diamond_bridge.ged`)

## User Scenarios & Testing

### User Story 1 - Multi-Source Geni Data Gathering & Master GEDCOM Merge (Priority: P1)
As a genealogist working around Geni's export size limits and private-branch restrictions, I want to combine partial Forest GEDCOM exports, Geni descendant PDF charts (with embedded Geni profile URIs), and curated bridge/obituary GEDCOM files into a single deduplicated `merged_geni_master.ged` so I have one unified master file for Topola and downstream scripts.

**Acceptance Scenarios**:
1. **Given** multiple overlapping `inputs/export-Forest.*.ged` files, **When** `step1_merge_geni.py` runs, **Then** records sharing a Geni xref (`@I...@`) are unioned without duplicating `INDI` entries.
2. **Given** `inputs/*.pdf` descendant charts containing embedded `https://geni.com...` links, **When** `step1b_import_pdfs.py` runs, **Then** PDF nodes anchor onto matching Geni IDs and repair bidirectional `FAMC`/`FAMS` pointers.
3. **Given** `inputs/ann_diamond_bridge.ged` containing curated obituary URLs (`1 NOTE`), dates, maiden names (`Corcoran`, `Archetti`, `Higgins`, `Carroll`), inline nicknames, and `[Child of Richard & Catherine] /Gillespie/`, **When** `step1c_link_bridges.py` and `dedup_families.py` run, **Then** duplicate `FAM` records collapse cleanly and `merged_geni_master.ged` loads cleanly in Topola Viewer.

---

### User Story 2 - Generational Tree & Multi-Loop SVG Visualization (Priority: P2)
As a user analyzing large generational trees and complex marriage loops, I want both a full generational SVG (`family_tree_generational.svg`) and focused loop SVGs (`rhoda_armand_top3_loops.svg`, `ann_diamond.svg`) rendered via Graphviz DOT with straight port-offset parent-child lines and curved Bezier sibling/spouse arcs.

**Acceptance Scenarios**:
1. **Given** `merged_geni_master.ged` and a `MainPerson`, **When** `step3_build_svg.py` and `dot -Tsvg` run, **Then** `family_tree_generational.svg` renders ranked generations anchored on `MainPerson`'s oldest sibling.
2. **Given** `step4_dual_relations.py` detects close loops (`<= 2` gen span) and pedigree collapse in `dual_relationships_report.txt`, **When** `step5_highlight_loops.py`, `dot -Tsvg`, and `curve_svg_arcs.py` run, **Then** parallel parent-child edges are straight (`splines=line` + `:sw/:s/:se` ports), sibling edges arch upward (`Q` Bezier), and spouse edges arch downward.

---

### User Story 3 - Automated 4-Corner Cousin Diamond Finder & Rotated SVG Renderer (Priority: P3 - POC)
As a genealogist studying rare "double mutual cousin" squares, I want `find_diamonds.py` to scan `merged_geni_master.ged` for canonical 8-spouse, 4-corner mutual-cousin diamonds (`Diamond #1: Gorman/Corcoran <-> Anthony/Archetti <-> Joy/Higgins <-> Gillespie/Carroll`) and `draw_diamonds.py` to render `diamond_1.svg` as a 45° rotated diagram with -45° counter-rotated horizontal labels.

---

### User Story 4 - First-Cousin Wedding Dossier & Degrees of Separation Counts (Priority: P4)
As a researcher auditing cousin marriages and tree reachability, I want `cousin_weddings_dossier.py` to output `cousin_weddings_dossier.txt` (wedding dates/places, submitters, timestamps, fallback birth/death places, and Geni profile URLs) and `degree_counts.py` to output `degrees_of_separation.txt` across Civil/Consanguinity (blood-only, sibling=2), All Relatives/In-Laws (spouse=1, sibling=2), and Shortest Graph Hops (sibling=1, spouse=1).

## Functional Requirements
- **FR-001**: Merge overlapping Geni GEDCOMs (`step1_merge_geni.py`), descendant PDFs (`step1b_import_pdfs.py`), and curated bridge GEDCOMs (`step1c_link_bridges.py`) into Topola-compatible GEDCOM 5.5.1 (`merged_geni_master.ged`).
- **FR-002**: Deduplicate `FAM` records sharing identical spouse pairs (`dedup_families.py`) and audit tree integrity (`step2_audit_tree.py`).
- **FR-003**: Generate generational DOT/SVG (`step3_build_svg.py`) and loop-highlighted DOT/SVG (`step5_highlight_loops.py` + `curve_svg_arcs.py`).
- **FR-004**: Detect canonical 8-spouse, 4-corner cousin diamonds (`find_diamonds.py`) and render 45° rotated SVGs (`draw_diamonds.py`).
- **FR-005**: Generate `cousin_weddings_dossier.txt` and `degrees_of_separation.txt` automatically inside `run_all.ps1`.

---

## Addendum: Arbitrary Kinship Path Finder, Trunk-and-Branch Diagrams & Compact PNG Export

### Functional Requirements
1. **Arbitrary Two-Person Connection Search (`find_connection.py`):**
   * Resolve `--person1` and `--person2` by normalized name or `@I...@` XREF, optionally display shortest focal paths from `--main-person`, and support repeatable `--exclude-marriage "Spouse A, Spouse B"`, `--exclude-person`, and `--exclude-surname` filters.
   * Deduplicate multi-parent sibling paths by `@F...@` family-signature tuples (`fam_sig`) and factor out shared `@I...@`-bounded prefix and suffix stems.
2. **Trunk-and-Branch Diagram Rendering (`route_diagram_utils.py`, `step5_highlight_loops.py`, `render_5_shifrin_branches.py`):**
   * Order selected routes shortest-first; assign distinct primary numbers and high-contrast colors (**Gold**, **Purple**, **Green**, **Orange**, **Cyan**, **Magenta**) when routes diverge within the first 3 individuals (`1`, `2`, `3`...), and group late-diverging routes sharing `>= 4` trunk individuals under sub-letters (`4a`, `4b`...).
   * Deduplicate drawn `(u, v)` directed edges (`seen_edges`) so shared trunk segments render once and colored arrows appear only from each route's fork point onward.
   * Support `--legend` to append an XML-escaped, dynamically width-sized legend box (`append_legend_svg`) anchored at each route's exact fork point without right-edge clipping.
3. **Messaging-Ready 16-Color Indexed PNG Export (`svg_to_16color_png.py`):**
   * Convert any generated SVG via `--png` into a non-cropped, ClearType-neutralized 16-color fixed-palette PNG, iteratively scaling width by `sqrt(max_kb / actual_kb) * 0.97` until file size is `<= --max-kb` (default `100 KB`).
4. **Missing-From-Geni Audit (`report_missing_from_geni.py`):**
   * Identify all `INDI` records lacking a numeric Geni ID (`@I_PDF_*` unlinked book entries and manual bridge records) and output `missing_from_geni.html` and `missing_from_geni.txt` with BFS-resolved links to each person's nearest Geni-anchored relative.