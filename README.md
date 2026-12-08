# Geni Forest Merger, Endogamy / Loop Analyzer & Tree Visualizer

A Python + Graphviz genealogy pipeline that merges multiple **Geni.com** Forest GEDCOM exports and **Geni Descendant PDF reports** into a single deduplicated master GEDCOM (`merged_geni_master.ged`), audits for structural or chronological anomalies, detects close cousin marriages and multi-generation pedigree collapse loops, and renders interactive SVG diagrams.

---

## How the Pipeline Works

1. **`step0_clean_geni.py` & `step1_merge_geni.py` â€” Forest GEDCOM Merging:**
   - Combines multiple `export-Forest.*.ged` files into a unified `merged_geni_master.ged`, deduplicating overlapping `@I...@` and `@F...@` records while preserving Geni notes and dates.
2. **`step1b_import_pdfs.py` & `pdf_parser.py` â€” Descendant PDF Extraction:**
   - Parses Geni descendant report PDFs (`*_descendants_*.pdf`) when a branch cannot be exported as a Forest GEDCOM.
   - Tracks horizontal X-indentation (`gen_x`) so `+ Spouse` lines attach to the exact generation column (preventing multi-marriage spouses from attaching to a child), and extracts embedded Geni profile hyperlinks.
3. **`step1c_link_bridges.py` & `dedup_families.py` â€” Cross-Source Bridging & Deduplication:**
   - Bridges PDF individuals (`@I_PDF_...`) to Geni records (`@I...`) using exact `(first, last, birth_year)`, `(first, last, spouse_first)`, and parenthetical nickname matching (e.g., `Kato (Katherine)` <-> `Katherine (Kato)`).
   - Enforces biological chronology guards (rejecting merges where a child is born `< 13` years after a parent or placeholder `?` surnames) and collapses duplicate parallel marriages (`dedup_families.py`).
4. **`step2_audit_tree.py` & `step3_build_svg.py` â€” Full Tree Audit & Generational SVG:**
   - Anchors generational tiers (`Gen -8` through `Gen +3`) and outputs `family_network.dot`, which Graphviz renders to **`family_tree_generational.svg`**.
5. **`step4_dual_relations.py`, `bipartite_cycles.py` & `loop_verbiage.py` â€” Endogamy & Pedigree Collapse Detection:**
   - Models the family tree as a bipartite personâ€“family graph to find:
     - **Close Dual Relationships (`<= 2` generations apart):** Cousin marriages and sibling-exchange loops.
     - **Pedigree Collapse (`3+` generations apart):** Shared ancestral loops, including a targeted shortest-first simple-path scan between key ancestor/parent pairs (`Armand` <-> `Rhoda`).
     - **Flagged Anomalies:** Chronological impossibilities (child born `< 13` yrs after parent, or spouse age gaps `> 40` yrs) for human review.
   - Outputs human-readable summaries and exact paths to **`dual_relationships_report.txt`** and **`relationship_loops.dot`**.
6. **`step5_highlight_loops.py` â€” Multi-Loop Focused Subgraph Renderer:**
   - Renders up to 3 selected loops simultaneously with straight/polygonal offset tracks (**1st = Gold**, **2nd = Purple**, **3rd = Green**), numbered step labels (`#1`, `#2`, ...), and a dashed **Amber** connection stem tracing down to the anchor person (`David`).

---

## Prerequisites

- **Python 3.10+** with `pypdf` installed:
  ```powershell
  pip install pypdf
  ```
- **Graphviz** (`dot` executable on your system `PATH`):
  ```powershell
  winget install Graphviz.Graphviz
  ```

---

## Quick Start

### One-Click Full Rebuild (`run_all.ps1`)
Runs Steps 1 through 5, automatically selects the top 3 loops matching **Rhoda & Armand**, and renders both SVGs:

```powershell
.\run_all.ps1
```

### Custom Loop Selection
- **Auto-select top 3 loops matching any names:**
  ```powershell
  .\run_all.ps1 -MatchNames "Schiff","Fine"
  ```
- **Render specific loop IDs manually (Gold, Purple, Green):**
  ```powershell
  python step5_highlight_loops.py --loops "close:19,pedigree:5,pedigree:6"
  dot -Tsvg family_tree_highlighted.dot -o rhoda_armand_top3_loops.svg
  ```
- **Hide the amber connection stem from David:**
  ```powershell
  python step5_highlight_loops.py --loops "close:19" --no-stem
  ```

---

## Exporting Data from Geni.com (Best Practices)

Geni restricts full **Forest GEDCOM** exports on profiles outside your immediate family group or managed branches:

1. **When "Export Forest" is allowed (Preferred):**
   - Navigate to your **farthest-back known ancestor** on a branch -> **Actions -> Export -> Forest GEDCOM**.
   - **Tip to minimize redundant downloads:** Starting from your farthest-back ancestors on each distinct surname line and exporting their **Forest** (which includes bloodlines and in-law connections up to Geni's node cap) is the right strategy. Before downloading a neighboring ancestor's forest, check if they already appear in one of your existing `export-Forest.*.ged` filesâ€”if so, you only need to export branches that hit Geni's export boundary.
2. **When "Export Forest" is greyed out / restricted (PDF Fallback):**
   - Open the ancestor's profile -> **Actions -> Print / Export -> Descendant Report (PDF)**.
   - Save the PDF into the `inputs/` folder. `step1b_import_pdfs.py` will automatically parse the tree indentation and extract embedded Geni profile IDs to stitch it onto your master GEDCOM.

---

## How to View `merged_geni_master.ged` in Topola Genealogy Viewer

1. **Save the file:** Download `merged_geni_master.ged` to your computer (e.g., your Downloads folder or Desktop).
2. **Open Topola:** Go to **https://pewu.github.io/topola-viewer/** in any web browser (Chrome, Edge, Safari, or Firefox).
   - **Privacy note:** Topola runs 100% locally inside your web browser—your file is read directly from your device and is never uploaded to any server.
3. **Load the tree:** Click **Open File** (or **Load from file**) on the main screen and select `merged_geni_master.ged`.
4. **Explore the family network:**
   - **Switch to "All Relatives" view:** In the top toolbar, change the chart type from **Hourglass** to **All Relatives** to see ancestors, siblings, and cousins together on one continuous canvas.
   - **Navigate:** Click and drag to pan around, and use your scroll wheel (or trackpad pinch) to zoom in and out.
   - **Re-center on anyone:** Click any person's box to smoothly shift the tree to their branch (including their parents and in-laws).
   - **Search & read notes:** Use the search bar at the top to jump straight to any relative, or click a person to view their dates, biographies, and notes in the side panel.
---

## Repository Structure

```text
â”œâ”€â”€ run_all.ps1                  # One-click pipeline runner
â”œâ”€â”€ step0_clean_geni.py          # Raw Geni GEDCOM sanitizer
â”œâ”€â”€ step1_merge_geni.py          # Merges multiple Forest GEDCOMs
â”œâ”€â”€ step1b_import_pdfs.py        # Imports Geni Descendant PDFs
â”œâ”€â”€ step1c_link_bridges.py       # Cross-links PDF & GEDCOM records
â”œâ”€â”€ step2_audit_tree.py          # Structural & date sanity audit
â”œâ”€â”€ step3_build_svg.py           # Generates generational DOT graph
â”œâ”€â”€ step4_dual_relations.py      # Finds close loops & pedigree collapse
â”œâ”€â”€ step5_highlight_loops.py     # Renders Gold/Purple/Green loop SVGs
â”œâ”€â”€ pdf_parser.py                # X-indented Geni PDF parser
â”œâ”€â”€ dedup_families.py            # Parallel family & spouse deduplicator
â”œâ”€â”€ bipartite_cycles.py          # Biconnected & K-shortest path finder
â”œâ”€â”€ loop_verbiage.py             # Natural-language kinship summarizer
â”œâ”€â”€ gedcom_io.py                 # GEDCOM reader/writer utilities
â”œâ”€â”€ tree_layout.py               # Tiered layout helpers
â”œâ”€â”€ dot_writer.py                # Graphviz DOT formatting helpers
â”œâ”€â”€ merged_geni_master.ged       # Combined master GEDCOM output
â””â”€â”€ inputs/                      # Raw export-Forest.*.ged & *.pdf inputs
```

