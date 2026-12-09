# Tasks: Genealogy Loop Visualizer & 4-Corner Cousin Diamond Finder

- [x] **T001** Add obituary URLs and verified dates for Martin L. Gillespie Sr., Charles Lewis Gillespie, Teresa Frances Anthony, and William Benedict Joy Jr.
- [x] **T002** Add extracted spouses, children, grandchildren, maiden names (`Corcoran`, `Higgins`, `Archetti`, `Carroll`), and nicknames (`Betty`, `Buddy`, `Billy Boy`, `Little Peggy`).
- [x] **T003** Add neutral placeholder child `[Child of Richard & Catherine] /Gillespie/` to `@F_ANN_GILLESPIE_JOY@`.
- [x] **T004** Configure `step5_highlight_loops.py` with `splines=line`, directional port offsets, and `sib_`/`sp_` edge IDs.
- [x] **T005** Implement `curve_svg_arcs.py` for upward sibling and downward spouse Bezier arcs.
- [x] **T006** Implement `find_diamonds.py` to detect canonical 8-spouse, 4-corner mutual-cousin diamonds.
- [x] **T007** Implement `draw_diamonds.py` to render rotated 45° diamond SVGs and wire into `run_all.ps1`.
- [ ] **T008** Replace `[Child of Richard & Catherine] /Gillespie/` once confirmed with the Geni profile manager.
- [ ] **T009** Add dynamic label collision avoidance in `draw_diamonds.py` for crowded corners.
