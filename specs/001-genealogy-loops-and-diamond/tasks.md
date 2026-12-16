# Tasks: Genealogy Loop Visualizer, Diamond Finder & Degree Analyzer

- [x] **T001** Add obituary URLs and verified dates for Martin L. Gillespie Sr., Charles Lewis Gillespie, Teresa Frances Anthony, and William Benedict Joy Jr.
- [x] **T002** Add extracted spouses, children, grandchildren, maiden names (`Corcoran`, `Higgins`, `Archetti`, `Carroll`), and nicknames (`Betty`, `Buddy`, `Billy Boy`, `Little Peggy`).
- [x] **T003** Add neutral placeholder child `[Child of Richard & Catherine] /Gillespie/` to `@F_ANN_GILLESPIE_JOY@`.
- [x] **T004** Configure `step5_highlight_loops.py` with `splines=line`, directional port offsets, and `sib_`/`sp_` edge IDs.
- [x] **T005** Implement `curve_svg_arcs.py` for upward sibling and downward spouse Bezier arcs.
- [x] **T006** Implement `find_diamonds.py` and `draw_diamonds.py` for rotated 45° 4-corner cousin diamond SVGs.
- [x] **T007** Implement `cousin_weddings_dossier.py` for first-cousin marriage audit & Geni URL generation.
- [x] **T008** Implement `degree_counts.py` for Civil/Consanguinity, All Relatives/In-Laws, and Shortest Graph Hops separation tables.
- [ ] **T009** Replace `[Child of Richard & Catherine] /Gillespie/` once confirmed with the Geni profile manager.

---

## Completed Tasks: Interactive Path Finder, Trunk-and-Branch Visuals & 16-Color PNG Export

- [x] **T16:** Centralize all remaining dataset-specific cleaning rules, bridges, verified age-gap pairs, and `[named_loops]` into `errata.ini` and `errata_template.ini` (`step0_clean_geni.py`, `errata_loader.py`, `run_all.ps1`).
- [x] **T17:** Document all graph algorithms, BFS/DFS traversals, deduplication passes, Tarjan cycle detection, and Bezier SVG geometry in `ALGORITHMS.md` and link from `README.md`.
- [x] **T18:** Implement `report_missing_from_geni.py` to generate `missing_from_geni.html` and `missing_from_geni.txt` with nearest Geni anchor links.
- [x] **T19:** Implement `find_connection.py` with `--exclude-marriage`, `--exclude-person`, `--exclude-surname`, family-signature deduplication, and prefix/suffix stem factoring.
- [x] **T20:** Create shared `route_diagram_utils.py` and upgrade `step5_highlight_loops.py`, `find_connection.py`, and `render_5_shifrin_branches.py` with 6-color trunk-and-branch deduplication, `a`/`b` late-divergence grouping, and auto-sized fork-point legends.
- [x] **T21:** Implement `svg_to_16color_png.py` with ClearType grayscale neutralization, locked 16-color palette quantization, and square-root `--max-kb` auto-scaling.