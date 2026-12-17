# Implementation Plan: End-to-End Geni Export Merger, Tree Visualizer & Kinship Analyzer

- **Stack**: Python 3.x (standard library only: `re`, `argparse`, `html`, `collections`), Graphviz (`dot -Tsvg`), PowerShell 5.1/7+, Topola Genealogy Viewer (client-side browser viewer for `merged_geni_master.ged`).
- **Pipeline Modules**:
  1. **Ingestion & Merge**: `step0_clean_geni.py` -> `step1_merge_geni.py` -> `step1b_import_pdfs.py` (`pdf_parser.py`) -> `step1c_link_bridges.py` -> `dedup_families.py` -> `step2_audit_tree.py`.
  2. **Generational & Loop SVGs**: `step3_build_svg.py` (`tree_layout.py`, `dot_writer.py`, `anchor_utils.py`) -> `step4_dual_relations.py` (`bipartite_cycles.py`, `loop_verbiage.py`) -> `step5_highlight_loops.py` -> `curve_svg_arcs.py`.
  3. **Diamond & Kinship Analytics**: `find_diamonds.py` -> `draw_diamonds.py` -> `cousin_weddings_dossier.py` -> `step2b_degree_counts.py`.

---

## Architecture & Implementation Plan Update: Shared Diagram Utilities & Indexed PNG Pipeline

### Module Additions
* **`route_diagram_utils.py`:** Centralizes the 6-color palette (`ROUTE_PALETTE`), shortest-first late-divergence grouping (`group_routes_by_divergence`), and dynamic SVG `viewBox` expansion + XML-escaped legend rendering (`append_legend_svg`).
* **`svg_to_16color_png.py`:** Wraps SVGs in a CSS-scaled HTML viewport for headless Edge/Chrome (`--force-device-scale-factor=1.25` + `BILINEAR` downsampling + `ImageChops` auto-crop), neutralizes ClearType sub-pixel RGB fringes on text into a 6-step grayscale luminance ramp, quantizes without dithering onto a locked 16-color palette, and converges under `--max-kb` via square-root width scaling.
* **`find_connection.py` & `render_5_shifrin_branches.py`:** Reuse `tree_layout.compute_generations` and `order_rank_nodes` with `--branch-order` priority and locked `rank=same` invisible edges so multi-branch connection excerpts render cleanly left-to-right with curved Bezier sibling/spouse arcs (`curve_svg_arcs.py`).
* **`report_missing_from_geni.py`:** Runs unweighted BFS over the merged family graph to pair unlinked profiles with their nearest Geni profile URL.