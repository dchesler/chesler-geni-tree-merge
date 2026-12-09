# Implementation Plan: End-to-End Geni Export Merger, Tree Visualizer & Kinship Analyzer

- **Stack**: Python 3.x (standard library only: `re`, `argparse`, `html`, `collections`), Graphviz (`dot -Tsvg`), PowerShell 5.1/7+, Topola Genealogy Viewer (client-side browser viewer for `merged_geni_master.ged`).
- **Pipeline Modules**:
  1. **Ingestion & Merge**: `step0_clean_geni.py` -> `step1_merge_geni.py` -> `step1b_import_pdfs.py` (`pdf_parser.py`) -> `step1c_link_bridges.py` -> `dedup_families.py` -> `step2_audit_tree.py`.
  2. **Generational & Loop SVGs**: `step3_build_svg.py` (`tree_layout.py`, `dot_writer.py`, `anchor_utils.py`) -> `step4_dual_relations.py` (`bipartite_cycles.py`, `loop_verbiage.py`) -> `step5_highlight_loops.py` -> `curve_svg_arcs.py`.
  3. **Diamond & Kinship Analytics**: `find_diamonds.py` -> `draw_diamonds.py` -> `cousin_weddings_dossier.py` -> `degree_counts.py`.
