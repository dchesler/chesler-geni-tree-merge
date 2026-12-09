# Implementation Plan: Genealogy Loop Visualizer & 4-Corner Cousin Diamond Finder

- **Stack**: Python 3.x (standard library only: `re`, `argparse`, `html`, `collections`), Graphviz (`dot -Tsvg`), PowerShell.
- **Structure**: `inputs/ann_diamond_bridge.ged`, `step5_highlight_loops.py`, `curve_svg_arcs.py`, `find_diamonds.py`, `draw_diamonds.py`, `run_all.ps1`, `specs/001-genealogy-loops-and-diamond/`.
- **Design**:
  1. `step5_highlight_loops.py` emits `splines=line` + `:sw/:s/:se` ports; `curve_svg_arcs.py` bends `sib_*` upward and `sp_*` downward via quadratic `Q` Bezier paths.
  2. `find_diamonds.py` runs a canonicalized 4-cycle search across grandparent `FAM` nodes bridged by married children with `len(chil) >= 1`.
  3. `draw_diamonds.py` draws an axis-aligned square inside `<g transform="rotate(45 500 500)">` with `rotate(-45 x y)` on every text label.
