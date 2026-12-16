# Algorithm & Data-Structure Reference (`ALGORITHMS.md`)

This document explains **how** each script in the **ToMergeAI** pipeline works under the hood—including graph representations, traversal invariants, deduplication passes, coordinate-based PDF parsing, topological generation assignment, cycle decomposition, and SVG geometry.

---

## 1. Core Data Structures & Shared Helpers

### `gedcom_io.py` — Line-Oriented Level-1 Block Parser
* **Representation:** Parses flat GEDCOM 5.5.1 files line-by-line into record dictionaries (`{xref, tag, header, lines}`). Level-1 tags (`1 NAME`, `1 BIRT`, `1 FAMC`, `1 FAMS`, etc.) and their subordinate Level-2/3 tags (`2 DATE`, `2 PLAC`) are grouped into immutable `tuple` blocks (`group_level1_blocks`).
* **Why Tuples:** Storing each Level-1 sub-tree as a hashable `tuple` allows `O(1)` set-membership checks (`block not in seen_blocks[xref]`) when merging overlapping GEDCOM exports without duplicating facts or citations.

### `anchor_utils.py` — Focal-Person & Generation-0 Context Resolution
* **Normalized Token Matching:** Strips parenthetical/bracketed nicknames (`\([^)]*\)|\[[^\]]*\]`), lowercases, and splits names into token sets. Resolves `--main-person` first by exact normalized string equality, falling back to token-subset matching.
* **Generation-0 Anchor Selection:** Looks up the focal person's `FAMC` record, collects all sibling `CHIL` records, sorts them by `(birth_year, xref)`, and designates the **oldest sibling** (`gen0_anchor_xref`) and their first spouse (`gen0_spouse_xref`) as the `Gen 0` baseline for layout tiering.

### `errata_loader.py` — Configuration-Driven Exception Registry
* **Case-Preserving INI Parsing:** Instantiates `configparser.ConfigParser()` with `cfg.optionxform = str` so case-sensitive GEDCOM XREFs (`@I...@`) and names are preserved verbatim across `[step0_clean_exclusions]`, `[do_not_merge_pairs]`, `[custom_nicknames]`, `[highlight_focus_ids]`, `[pdf_to_geni_bridges]`, and `[verified_large_gap_pairs]`.

---

## 2. Ingestion, Deduplication & Bridging (`Step 00` – `Step 1c`)

### `step00_find_oldest_ancestors.py` — Upward BFS Terminal-Ancestor Discovery
* **Upward Breadth-First Search (BFS):** Initializes a FIFO `collections.deque` at `root` with an empty step list `[]` and a `best_path` dictionary (`{xref: ['father', 'mother', ...]}`) acting as the visited set.
* **Traversal Rule:** Pops `(curr, steps)`, inspects every `FAMC` family for `HUSB` (`"father"`) and `WIFE` (`"mother"`), and enqueues unvisited parents with `steps + [role]`. Because BFS explores level-by-level, the first time any ancestor is reached is guaranteed to be their shortest direct bloodline path.
* **Terminal Grouping:** Any visited ancestor with zero known parents in `FAMC` is recorded in `terminals`. Terminal ancestors whose child sets (`frozenset` of `CHIL` XREFs across all `FAMS` records) are identical are paired together in `oldest_ancestors_to_download.html` so you only export one spouse's descendant forest.

### `step1_merge_geni.py` & `dedup_families.py` — Multi-Pass Entity & Family Deduplication
* **Record-Level Union:** Iterates across all `.ged` files in `inputs/`, keyed by canonical `@I...@` / `@F...@` XREF, unioning unique Level-1 tuple blocks while keeping only the latest `1 CHAN` timestamp.
* **Bidirectional Link Repair:** Scans every `FAM` record's `HUSB`, `WIFE`, and `CHIL` pointers and injects any missing reciprocal `1 FAMS` or `1 FAMC` blocks on the referenced `INDI` records.
* **Parentless Sibling Placeholders:** Any `FAM` with `> 1` `CHIL` and neither `HUSB` nor `WIFE` receives a synthetic `@I_PLACEHOLDER_<FAM>@` father inheriting the children's surname so downstream tree renderers keep siblings grouped.
* **4-Pass Family & Spouse Deduplication (`dedup_families.py`):**
  * **Pass 0 (Same-Name Spouses):** Groups all spouses of a given person by normalized name; merges duplicates (preferring `@I...@` over `@I_PDF_...@`) unless birth years differ by `> 10` years or both have disjoint non-empty `FAMC` parent sets.
  * **Pass 0b (Maiden/Married Surname Shift):** Groups spouses of the same person by `(first_name, exact_birth_year)` to merge records where one export used a maiden surname and another used a married surname.
  * **Pass A (Identical Couple `FAM`s):** Keys every `FAM` by unordered spouse pair `frozenset({husb, wife})` and folds duplicate `FAM` records into one canonical `FAM`, unioning all `CHIL` and event blocks.
  * **Pass B (Single-Parent + Identical Child Tuple):** Keys remaining `FAM`s by `(wife, sorted_children)` and `(husb, sorted_children)` to merge parallel families where one source omitted a spouse.

### `step1b_import_pdfs.py` & `pdf_parser.py` — Geometric + Hyperlink PDF Extraction
* **Annotation & Text-Fragment Extraction:** Uses `pypdf` to extract two parallel streams per page:
  1. Clickable `/Annot` URI rectangles (`https://geni.com<digits>`), recording `[y_mid, x_left, geni_id, used_flag]`.
  2. Character/span transforms (`tm[5]` = Y-coordinate, `tm[4]` = X-coordinate) via `visitor_text`.
* **Line Clustering & Link Pairing:** Fragments within `<= 3.5` vertical points are clustered into lines and sorted left-to-right by `x`. Each numbered descendant (`^\d+\.\s+`) or spouse (`^\+`) line is matched to the closest unused URI annotation within `6.0` vertical points; matched individuals receive canonical `@I<geni_id>@` XREFs so they auto-merge with GEDCOM records, while unlinked entries receive `@I_PDF_<prefix>_<counter>@` XREFs.
* **Indentation Stack Reconstruction:** Maintains `gen_stack[gen] = (person_xref, fam_xref)` and `gen_x[gen] = content_x`. When a `+` spouse line appears, its `content_x` is matched to the deepest generation column `g` where `gen_x[g] <= content_x - 2.0`, attaching multiple marriages (`+` lines) to the exact spouse even across page breaks.

### `step1c_link_bridges.py` — Cross-Source PDF-to-Geni Entity Resolution
* **Exclusions & Guardrails:** Strips records matching `[step0_clean_exclusions]` (`errata.ini`) and detaches any `@F_PDF_` `FAMC` link whose parent first names conflict with an existing Geni `FAMC` on the same person.
* **Three Deterministic Matching Passes (Unique-Target Only):** Resolves `@I_PDF_` nodes against `@I...@` nodes only when a candidate set has `len(targets) == 1` and passes `target_conflicts()` (birth-year delta `<= 15` yrs, spouse age gap `<= 45` yrs, parent-child age gap `>= 13` yrs, and non-conflicting parent first names):
  * **Pass 1:** Exact `(first_name, last_name, birth_year)`.
  * **Pass 2:** Exact `(first_name, last_name, spouse_first_name)`.
  * **Pass 3:** Female maiden-to-married bridge on `(first_name, spouse_first_name)` when `SEX != 'M'`.
* **Explicit Overrides:** Applies `[pdf_to_geni_bridges]` from `errata.ini` and merges duplicate `Unknown` spouses on the same individual.

---

## 3. Graph Auditing & Kinship Metrics (`Step 2` & `Step 2b`)

### `step2_audit_tree.py` — Connected-Component BFS & Text-Chart Cross-Check
* **Undirected Graph Construction:** Treats every `INDI` as a vertex and connects all members (`HUSB`, `WIFE`, `CHIL`) within each `FAM` as an undirected clique.
* **Connected Components via BFS:** Iterates through all unvisited `INDI` vertices, running a queue-based BFS (`visited` set + `deque`) to partition the graph into connected tree islands sorted descending by component size, while flagging any multi-child `FAM` lacking both `HUSB` and `WIFE`.

### `step2b_degree_counts.py` — Multi-Metric BFS Degrees of Separation
* **Three Graph Topologies:** Builds three distinct adjacency maps (`dict[xref, set[xref]]`) from `merged_geni_master.ged`:
  1. **Civil / Consanguinity (`adj_civil`):** Edges only between `parent <-> child` (siblings are distance 2 via a shared parent; spouses are excluded so only blood relatives are reachable).
  2. **Relatives & In-Laws (`adj_social_s2`):** Adds `husband <-> wife` edges (`distance = 1`), keeping `sibling <-> sibling` at distance 2 via parents.
  3. **Shortest Graph Hops (`adj_social_s1`):** Adds direct `sibling <-> sibling` edges (`distance = 1`) alongside parent-child and spouse edges.
* **Level-Order BFS:** Runs `bfs_counts(root, adj)` maintaining an indexed dictionary `dist = {root: 0}` of visited nodes and a FIFO `deque`. Only nodes not yet in `dist` get added with `dist[v] = dist[u] + 1`, grouping nodes into concentric rings (`by_deg[d]`) and reporting per-degree and cumulative counts.

---

## 4. Generational Tiering & Full-Tree Layout (`Step 3`)

### `tree_layout.py` — Chronological Seeding, BFS Propagation & Topological Enforcement
* **Chronological Seeding:** Assigns initial integer generation tiers anchored around `1960 = Gen 0` at `28` years per generation: `round((birth_year - 1960) / 28.0)` (falling back to `(death_year - 65 - 1960) / 28.0` if birth year is absent).
* **Signed-Delta BFS Propagation:** Constructs a weighted directed graph where `spouse <-> spouse` has `delta = 0`, `parent -> child` has `delta = +1`, and `child -> parent` has `delta = -1`. A `deque` seeded with all dated nodes propagates `gen_map[v] = gen_map[u] + delta` to all undated relatives.
* **Topological Relaxation Loop:** Runs up to 12 relaxation passes over every `FAM` enforcing `gen_map[child] >= max(gen_map[husb], gen_map[wife]) + 1` so no child ever renders on or above a parent's rank even when birth dates are missing or skewed.
* **DFS Family-Cluster Ordering (`order_rank_nodes`):** Performs a depth-first traversal starting from root ancestors (`not in has_parents`), visiting `person -> spouse -> their children` in chronological marriage order so sibling subtrees stay contiguous horizontally within each `{ rank=same; ... }` tier.

### `dot_writer.py` — HTML-Table Couple/Cluster Fusion for Graphviz
* **Card Fusion:** Fuses monogamous same-generation couples into single Graphviz `shape=plain` HTML `<TABLE>` nodes (`COUPLE_<FAM>`) with left/right ports (`:p1`, `:p2`) and a center marriage cell (`:m`), and fuses 2-to-4-spouse clusters into `MULTI_<INDI>` horizontal cards (`sp0 | m0 | prim | m1 | sp1`). This eliminates horizontal edge crossings between spouses before `dot` runs network-simplex ranking.

---

## 5. Cycle Decomposition, Diamond Detection & Loop Rendering (`Step 4` – `Step 5b`)

### `bipartite_cycles.py` — Tarjan Biconnected Components & Shortest Simple Paths
* **Bipartite Incidence Graph:** Models both `INDI` and `FAM` records as vertices (`@I...@` and `@F...@`), with labeled directed incidence edges (`husband in`, `wife in`, `child in` and their inverses). Every cycle in this bipartite graph alternates `INDI -> FAM -> INDI -> ...`.
* **Tarjan's DFS Articulation/Biconnected Algorithm (`find_biconnected_loops`):** Tracks discovery times (`tin[u]`), low-link values (`low[u]`), and an `edge_stack`. Whenever a child `v` satisfies `low[v] >= tin[u]`, edges are popped down to `(u, v)` to extract a maximal biconnected component (`comp_nodes`). Components with `>= 4` vertices contain at least one simple cycle.
* **Bounded Simple-Path BFS (`find_simple_paths`):** Uses a queue storing `(curr, path, seen_set)` to enumerate shortest-first simple paths up to `max_edges = 36` while blocking the direct spousal `FAM` edge, isolating every distinct ancestral loop between two parents.

### `step4_dual_relations.py` & `loop_verbiage.py` — Kinship Classification & Multi-Apex Summarization
* **Cycle Extraction & Filtering:** For each edge `(start_node, nxt)` inside a biconnected component, temporarily removes that edge and runs `shortest_path()` to close the shortest elementary cycle through it, deduplicating cycles by `frozenset(cycle_indis)`.
* **Multi-Apex & Compressed Cousin-Degree Verbiage (`loop_verbiage.py`):**
  * Tracks cumulative vertical height (`+1` for `child-parent`, `-1` for `parent-child`, `0` for `spouses`/`siblings`) around the closed cycle to identify every local maximum (`find_loop_apexes`), handling multi-apex loops where two separate ancestral lines intersect.
  * Compresses consecutive upward (`up`) and downward (`down`) steps between marriages into standard genealogical terms: `degree = min(up, down) - 1` and `removed = abs(up - down)` (e.g., *"2nd cousin once removed"*).
* **Double & Sesqui (1.5) Cousin Detection (`find_double_and_sesqui_cousins`):** Compares all pairs of distinct families `(H1, W1)` and `(H2, W2)` across both parallel `(H1~H2, W1~W2)` and cross `(H1~W2, W1~H2)` pairings. Full siblings (`2` shared parents) score `1.0` and half-siblings (`1` shared parent) score `0.5`; pairs summing to `2.0` are classified as **Double 1st cousins** and `1.5` as **sesquicousins** (1.5 cousins).
* **Direct Bloodline Cousin Marriages (`find_direct_bloodline_marriages`):** Runs upward ancestor BFS from both `HUSB` and `WIFE` of every marriage, intersects their ancestor sets, filters to Lowest Common Ancestors (LCAs), groups co-parent couples at equal depth, and computes exact cousin degree and removal.

### `find_diamonds.py` & `draw_diamonds.py` — 4-Corner Mutual-Cousin Diamond Geometry
* **4-Cycle Search on Grandparent-Couple Graph (`find_diamonds.py`):** Builds an adjacency graph where vertices are grandparent `FAM` couples (`g1, g2`) and an edge exists whenever a child of `g1` married a child of `g2` and had children. Searches for canonical 4-cycles `(g1, g2, g3, g4)` with 8 distinct spouses (`len(spouses) == 8`).
* **Rotated 45° SVG Rendering (`draw_diamonds.py`):** Places the 4 grandparent couples at the corners of an axis-aligned square (`(245,245)`, `(755,245)`, `(755,755)`, `(245,755)`) wrapped inside `<g transform="rotate(45 500 500)">` so the square renders as a diamond, counter-rotating each text label by `-45°` around its anchor point so all names remain horizontal.

### `step5_highlight_loops.py` & `curve_svg_arcs.py` — Multi-Loop Overlay & Quadratic Bezier Arcs
* **Color-Layered Loop Overlay (`step5_highlight_loops.py`):** Resolves up to 3 selected loops (`Gold`, `Purple`, `Green`), orients each cycle consistently around the focal person/parents, merges the subgraph of involved `INDI` and `FAM` nodes, and attaches numbered `constraint=false` directed overlay edges (`#1`, `#2`, ...) using distinct compass ports (`:nw/:n/:ne` for siblings, `:sw/:s/:se` for spouses).
* **SVG Quadratic Bezier Bending (`curve_svg_arcs.py`):** Post-processes Graphviz's straight `M x1,y1 ... x2,y2` polyline paths on `id="sib_*"` and `id="sp_*"` edges into smooth quadratic Bezier curves `Q mx,cy x2,y2`—curving sibling arcs upward (`y1 - lift`) and spouse arcs downward (`y1 + lift`) with layer-dependent vertical offsets (`lift = min(55, max(24, span * 0.11)) + layer * 10`) and repositions each `<text>` label onto the curve's midpoint apex.

### `step5b_cousin_weddings.py` — First-Cousin Wedding Provenance Dossier
* **Grandparent Intersection & Provenance Lookup:** Intersects `grandparents_of(husb)` and `grandparents_of(wife)` (excluding sibling pairs), then resolves `MARR`, `BIRT`, `DEAT`, `BURI`, `RESI`, `SUBM` submitter names, `CHAN` timestamps, `NOTE` records, and direct `https://geni.com<id>` URLs into a structured dossier.

---

## 6. Arbitrary Path Factoring, Trunk-and-Branch Grouping & 16-Color PNG Rasterization

### `find_connection.py` — Constrained Bipartite Path Search & Pinch-Point Stem Factoring
* **Node & Marriage Filtering:** Resolves `--exclude-marriage`, `--exclude-person`, and `--exclude-surname` arguments into a `blocked_nodes` set (`@F...@` and `@I...@` XREFs) and strips them from the bipartite adjacency map before invoking `find_simple_paths()`.
* **Family-Signature Deduplication:** Collapses parallel paths caused by traversing a father vs. mother into the same sibling group by keying each path on its ordered tuple of `@F...@` family XREFs (`fam_sig`).
* **Common Prefix & Suffix Stem Extraction (`deduplicate_and_factor`):** Computes the longest shared `@I...@`-bounded prefix and suffix across all unique routes so pinch-point trunks are printed once while only the distinct middle bridge segments are enumerated.

### `route_diagram_utils.py` & `step5_highlight_loops.py` — Late-Divergence `a`/`b` Grouping & Trunk-and-Branch Arrow Deduplication
* **Shortest-First Divergence Grouping (`group_routes_by_divergence`):** Sorts selected routes by ascending step length. Routes that diverge within the first 3 individuals receive distinct top-level numbers and colors (`1`, `2`, `3`, `4` — **Gold**, **Purple**, **Green**, **Orange**, **Cyan**, **Magenta**); routes sharing `>= 4` consecutive individuals along their trunk before branching further out are grouped under the same main number with sub-letters (`4a`, `4b`...).
* **Zero-Overlap Edge Deduplication (`seen_edges`):** Tracks drawn `(u, v)` directed pairs across ordered routes so the shortest trunk route draws the shared stem once and each subsequent branch draws colored arrows strictly from its fork node onward, with legend entries anchored at each route's exact fork node.
* **Dynamic Legend Sizing (`append_legend_svg`):** Measures the longest XML-escaped legend entry (`max_chars * 7.6 + 96.0`), expands the SVG `viewBox` width and height automatically so right-edge text never clips, and replaces any prior `<g id="route_legend">` block idempotently.

### `svg_to_16color_png.py` — ClearType-Neutralized Supersampling & Square-Root Size Convergence
* **Full-Viewport Headless Scaling:** Wraps the SVG in an HTML container with explicit CSS pixel dimensions matching the `viewBox` aspect ratio and invokes headless Edge/Chrome at `--force-device-scale-factor=1.25` followed by `BILINEAR` downsampling and `ImageChops` auto-cropping so wide diagrams never clip.
* **ClearType Sub-Pixel Neutralization:** Converts near-neutral pixels (`max(R,G,B) - min(R,G,B) < 38`) to pure luminance grayscale (`(77*R + 150*G + 29*B) >> 8`) before quantization, preventing sub-pixel text anti-aliasing fringes from snapping to pink or blue palette entries.
* **Locked 16-Color Fixed Palette:** Quantizes with `dither=Image.Dither.NONE` onto an explicit 16-entry palette (6-step grayscale ramp `#ffffff`..`#000000` for smooth text edges + 10 exact diagram colors), preserving 4-bit indexed PNG compression.
* **Square-Root Width Convergence:** If the resulting PNG exceeds `--max-kb` (default `100 KB`), iteratively scales the target width by `sqrt(max_kb / actual_kb) * 0.97` (enforcing a minimum step of `80 px`), typically converging just under `100 KB` in 1–2 passes.

### `report_missing_from_geni.py` — Unlinked-Profile Audit & Nearest-Anchor BFS
* **Source Provenance Partitioning:** Classifies `INDI` records without a numeric Geni ID (`@I<digits>@` or `RFN geni:<digits>`) into manual bridge records (`@I_ANN_*`) versus unlinked PDF book extractions (`@I_PDF_*`), and runs an unweighted BFS (`nearest_geni_anchor`) to locate each person's closest Geni-linked relative and hyperlink URL.