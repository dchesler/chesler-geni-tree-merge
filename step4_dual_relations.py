import os
import re
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph, find_biconnected_loops, shortest_path, find_simple_paths
from loop_verbiage import (
    extract_metadata,
    format_person_chain,
    summarize_loop_verbiage,
    write_loops_dot,
)

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
REPORT_TXT = os.path.join(INPUT_DIR, "dual_relationships_report.txt")
LOOPS_DOT = os.path.join(INPUT_DIR, "relationship_loops.dot")

ANCHOR_IDS = ("@I5630138687570101680@", "@I5630264564250081239@")

VERIFIED_LARGE_GAP_PAIRS = [
    ("bernard schwartz", "sari"),
    ("bernard schwartz", "charlotte"),
]

def normalize_person_name(raw_name):
    s = re.sub(r"\([^)]*\)", "", str(raw_name)).lower()
    return re.sub(r"\s+", " ", s).strip()

def extract_birth_year(year_str):
    if not year_str:
        return None
    m = re.search(r"\b(1[789]\d{2}|20\d{2})\b", str(year_str))
    return int(m.group(1)) if m else None

def compute_cycle_gen_span(closed_loop, fam_parents):
    """Computes vertical generational span using fam_parents {fam_xref: (husb, wife)}."""
    rel_gen = 0
    gens = [0]
    for i in range(0, len(closed_loop) - 2, 2):
        u = closed_loop[i][0]
        fam = closed_loop[i + 1][0]
        v = closed_loop[i + 2][0]
        parents = set(fam_parents.get(fam, ()))
        u_is_parent = u in parents
        v_is_parent = v in parents
        if not u_is_parent and v_is_parent:
            rel_gen += 1
        elif u_is_parent and not v_is_parent:
            rel_gen -= 1
        gens.append(rel_gen)
    return max(gens) - min(gens)

def detect_impossible_links(closed_loop, years, names, fam_parents, max_spouse_gap=40):
    reasons = []
    for i in range(0, len(closed_loop) - 2, 2):
        u = closed_loop[i][0]
        fam = closed_loop[i + 1][0]
        v = closed_loop[i + 2][0]
        parents = set(fam_parents.get(fam, ()))
        u_is_parent = u in parents
        v_is_parent = v in parents
        nu, nv = names.get(u, u), names.get(v, v)
        yu, yv = extract_birth_year(years.get(u)), extract_birth_year(years.get(v))

        if u_is_parent and v_is_parent and yu and yv:
            gap = abs(yu - yv)
            if gap > max_spouse_gap:
                reasons.append(f"Large spouse age gap ({gap} yrs): {nu} ({yu}) & {nv} ({yv})")
        elif not u_is_parent and v_is_parent and yu and yv and (yu - yv < 13):
            reasons.append(f"Child born <13 yrs after parent: {nu} ({yu}) & parent {nv} ({yv})")
        elif u_is_parent and not v_is_parent and yu and yv and (yv - yu < 13):
            reasons.append(f"Child born <13 yrs after parent: {nv} ({yv}) & parent {nu} ({yu})")
    return reasons


def find_direct_bloodline_marriages(records, names, fam_parents, adj, anchor_xref):
    """Finds every marriage (HUSB, WIFE) sharing a pure upward blood ancestor (twice-appearing ancestors)."""
    parents_of = {}
    for ix, parents in fam_parents.items():
        pass
    # Build child -> set of parent xrefs from FAM records
    child_to_parents = {}
    marriages = []
    for rec in records:
        if rec["tag"] == "FAM":
            fx = rec["xref"]
            h = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 HUSB @")), None)
            w = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 WIFE @")), None)
            chils = [f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 CHIL @")]
            if h and w:
                marriages.append((fx, h, w, chils))
            for c in chils:
                s = child_to_parents.setdefault(c, set())
                if h:
                    s.add(h)
                if w:
                    s.add(w)

    def get_ancestors(start):
        # Returns dict: anc_xref -> (gen_dist, path_list)
        anc = {start: (0, [start])}
        q = [(start, 0, [start])]
        while q:
            curr, d, path = q.pop(0)
            for p in sorted(child_to_parents.get(curr, ())):
                if p not in anc:
                    anc[p] = (d + 1, path + [p])
                    q.append((p, d + 1, path + [p]))
        return anc

    def cousin_term(d1, d2):
        deg = min(d1, d2) - 1
        rem = abs(d1 - d2)
        if deg <= 0:
            return "direct/sibling"
        ords = {1: "1st", 2: "2nd", 3: "3rd"}
        o = ords.get(deg, f"{deg}th")
        r_str = "" if rem == 0 else (" once removed" if rem == 1 else (" twice removed" if rem == 2 else f" {rem}x removed"))
        return f"{o} cousins{r_str}"

    results = []
    for fx, h, w, chils in marriages:
        anc_h = get_ancestors(h)
        anc_w = get_ancestors(w)
        shared = set(anc_h.keys()) & set(anc_w.keys()) - {h, w}
        if not shared:
            continue
        # Keep only lowest common ancestors (exclude ancestors whose child is also in shared)
        lcas = [
            a for a in shared
            if not (child_to_parents.keys() & shared and any(a in child_to_parents.get(c, ()) for c in shared))
        ]
        # Group co-parents (husband & wife at the apex) together
        lcas.sort(key=lambda a: (anc_h[a][0] + anc_w[a][0], names.get(a, a)))
        seen_lca = set()
        for a in lcas:
            if a in seen_lca:
                continue
            d1, path_h = anc_h[a]
            d2, path_w = anc_w[a]
            # Check if a's spouse is also an LCA at the exact same distances
            co_spouses = [
                b for b in lcas
                if b != a and b not in seen_lca and anc_h[b][0] == d1 and anc_w[b][0] == d2
                and any(b in fam_parents.get(f, ()) and a in fam_parents.get(f, ()) for f in fam_parents)
            ]
            seen_lca.add(a)
            seen_lca.update(co_spouses)
            apex_names = " & ".join(names.get(x, x) for x in [a] + co_spouses)
            rel_lbl = cousin_term(d1, d2)
            stem = shortest_path(adj, anchor_xref, {h, w, fx}) if anchor_xref else []
            results.append((d1 + d2, h, w, apex_names, rel_lbl, path_h, path_w, stem))

    results.sort(key=lambda r: (r[0], names.get(r[1], "")))
    return results


def _fmt_oxford_list(items):
    items = [x for x in items if x]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"

def find_double_and_sesqui_cousins(records, names, fam_parents, adj, anchor_xref):
    """Finds Double 1st Cousins (2.0) and 1.5 / Sesqui Cousins (1.5) from sibling/half-sibling exchanges."""
    child_to_parents = {}
    fams = []
    for rec in records:
        if rec["tag"] == "FAM":
            fx = rec["xref"]
            h = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 HUSB @")), None)
            w = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 WIFE @")), None)
            chils = [f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 CHIL @")]
            if h and w and chils:
                fams.append((fx, h, w, chils))
            for c in chils:
                s = child_to_parents.setdefault(c, set())
                if h:
                    s.add(h)
                if w:
                    s.add(w)

    def sibling_degree(p1, p2):
        if not p1 or not p2 or p1 == p2:
            return 0.0, []
        par1 = {x for x in child_to_parents.get(p1, ()) if x}
        par2 = {x for x in child_to_parents.get(p2, ()) if x}
        shared = sorted(par1 & par2)
        if not shared:
            return 0.0, []
        if len(shared) >= 2:
            return 1.0, shared
        return 0.5, shared

    results = []
    for i in range(len(fams)):
        fx1, h1, w1, c1 = fams[i]
        for j in range(i + 1, len(fams)):
            fx2, h2, w2, c2 = fams[j]
            if len({h1, w1, h2, w2}) < 4:
                continue
            # Check parallel (H1~H2 & W1~W2) and cross (H1~W2 & W1~H2) sibling links
            for (a1, a2, b1, b2) in ((h1, h2, w1, w2), (h1, w2, w1, h2)):
                deg_a, sh_a = sibling_degree(a1, a2)
                deg_b, sh_b = sibling_degree(b1, b2)
                if deg_a > 0 and deg_b > 0:
                    total = deg_a + deg_b
                    if total >= 2.0:
                        kind = "Double 1st cousins"
                    elif total >= 1.5:
                        kind = "sesquicousins"
                    else:
                        kind = "Double half-cousins"
                    g1 = _fmt_oxford_list([names.get(c, c) for c in c1])
                    g2 = _fmt_oxford_list([names.get(c, c) for c in c2])
                    sh_names = [names.get(x, x) for x in (sh_a + sh_b)]
                    stem = shortest_path(adj, anchor_xref, set(c1) | set(c2)) if anchor_xref else []
                    results.append((
                        -total, kind, g1, g2,
                        (names.get(h1, h1), names.get(w1, w1)),
                        (names.get(h2, h2), names.get(w2, w2)),
                        sh_names, stem
                    ))
    results.sort(key=lambda r: (r[0], r[2]))
    return results

def main():
    print(f"[Step 4] Loading {MERGED_GED}...", flush=True)
    records = parse_gedcom(MERGED_GED)
    years, sex, fam_parents = extract_metadata(records)

    print(f"[Step 4] Building bipartite graph from {len(records)} records...", flush=True)
    names, adj = build_bipartite_graph(records)

    anchor_xref = next((x for x in ANCHOR_IDS if x in names), None)

    print("[Step 4] Scanning graph for closed relationship loops...", flush=True)
    raw_comps = find_biconnected_loops(adj)
    print(f"[Step 4] Found {len(raw_comps)} raw cycle component(s); filtering & summarizing...", flush=True)

    loop_summaries = []
    flagged_loops = []
    seen_member_sets = set()

    for idx, comp in enumerate(raw_comps, 1):
        indis_in_comp = sorted(n for n in comp if n.startswith("@I"))
        if len(indis_in_comp) < 3:
            continue

        for start_node in indis_in_comp:
            for nxt, role in adj[start_node]:
                if nxt not in comp:
                    continue
                saved_adj = adj[nxt]
                adj[nxt] = [(n, r) for n, r in saved_adj if n != start_node]
                path_back = shortest_path(adj, nxt, {start_node}, allowed=comp, blocked=set())
                adj[nxt] = saved_adj
                if not path_back or len(path_back) < 6:
                    continue

                closed_loop = [(start_node, None), (nxt, role)] + path_back[1:]
                loop_fams = [n for n, _ in closed_loop if n.startswith("@F")]
                if len(loop_fams) != len(set(loop_fams)):
                    continue

                cycle_indis = sorted({n for n, _ in closed_loop if n.startswith("@I")})
                if len(cycle_indis) * 2 != len(closed_loop) - 1:
                    continue

                norm_cycle_names = [normalize_person_name(names.get(ix, "")) for ix in cycle_indis]
                if len(set(norm_cycle_names)) != len(norm_cycle_names):
                    continue

                fs = frozenset(cycle_indis)
                if len(cycle_indis) < 3 or fs in seen_member_sets:
                    continue

                if len(cycle_indis) <= 5:
                    fnames = [nm.split()[0] for nm in norm_cycle_names if nm]
                    if len(fnames) != len(set(fnames)):
                        continue

                verbiage = summarize_loop_verbiage(closed_loop, adj, names, years, sex, fam_parents)
                if verbiage.count("'s husband [") >= 2 or verbiage.count("'s wife [") >= 2:
                    continue

                gen_span = compute_cycle_gen_span(closed_loop, fam_parents)
                seen_member_sets.add(fs)

                stem = []
                if anchor_xref and anchor_xref in names and anchor_xref not in fs:
                    p = shortest_path(adj, anchor_xref, fs)
                    if p:
                        stem = p

                anomalies = detect_impossible_links(closed_loop, years, names, fam_parents)
                if anomalies:
                    flagged_loops.append((gen_span, len(cycle_indis), cycle_indis, stem, closed_loop, verbiage, anomalies))
                else:
                    loop_summaries.append((gen_span, len(cycle_indis), cycle_indis, stem, closed_loop, verbiage))

        # Targeted search for ALL simple loops directly connecting your parents (Armand <-> Rhoda)
    armand_ix = next((ix for ix, nm in names.items() if ix.startswith("@I") and "armand" in normalize_person_name(nm) and "chesler" in normalize_person_name(nm)), None)
    rhoda_ix = next((ix for ix, nm in names.items() if ix.startswith("@I") and "rhoda" in normalize_person_name(nm) and "corde" in normalize_person_name(nm)), None)
    if armand_ix and rhoda_ix:
        shared_fams = {f for f, _ in adj[armand_ix]} & {f for f, _ in adj[rhoda_ix]}
        parent_comp = next((c for c in raw_comps if armand_ix in c and rhoda_ix in c), None)
        for direct_fam in sorted(shared_fams):
            fam_role = next((r for f, r in adj[rhoda_ix] if f == direct_fam), "wife in")
            arm_role = next((r for p, r in adj[direct_fam] if p == armand_ix), "husband")
            paths = find_simple_paths(adj, armand_ix, rhoda_ix, allowed=None, blocked={direct_fam}, max_edges=36, max_results=60) if shortest_path(adj, armand_ix, {rhoda_ix}, blocked={direct_fam}) else []
            for p_back in paths:
                closed_loop = [(rhoda_ix, None), (direct_fam, fam_role), (armand_ix, arm_role)] + p_back[1:]
                loop_fams = [n for n, _ in closed_loop if n.startswith("@F")]
                if len(loop_fams) != len(set(loop_fams)):
                    continue
                cycle_indis = sorted({n for n, _ in closed_loop if n.startswith("@I")})
                if len(cycle_indis) * 2 != len(closed_loop) - 1:
                    continue
                norm_cycle_names = [normalize_person_name(names.get(ix, "")) for ix in cycle_indis]
                if len(set(norm_cycle_names)) != len(norm_cycle_names):
                    continue
                fs = frozenset(cycle_indis)
                if len(cycle_indis) < 3 or fs in seen_member_sets:
                    continue
                verbiage = summarize_loop_verbiage(closed_loop, adj, names, years, sex, fam_parents)
                gen_span = compute_cycle_gen_span(closed_loop, fam_parents)
                seen_member_sets.add(fs)
                stem = shortest_path(adj, anchor_xref, fs) if (anchor_xref and anchor_xref not in fs) else []
                anomalies = detect_impossible_links(closed_loop, years, names, fam_parents)
                if anomalies:
                    flagged_loops.append((gen_span, len(cycle_indis), cycle_indis, stem, closed_loop, verbiage, anomalies))
                else:
                    loop_summaries.append((gen_span, len(cycle_indis), cycle_indis, stem, closed_loop, verbiage))
    loop_summaries.sort(key=lambda item: (item[0], item[1]))
    flagged_loops.sort(key=lambda item: (item[0], item[1]))

    close_loops = [item for item in loop_summaries if item[0] <= 2]
    pedigree_loops = [item for item in loop_summaries if item[0] >= 3]

    combined_dot_loops = []

    double_cousins = find_double_and_sesqui_cousins(records, names, fam_parents, adj, anchor_xref)
    blood_marriages = find_direct_bloodline_marriages(records, names, fam_parents, adj, anchor_xref)
    with open(REPORT_TXT, "w", encoding="utf-8") as rep:
        rep.write("=== DOUBLE COUSINS & 1.5 (SESQUI) COUSINS (SIBLING EXCHANGES) ===\n\n")
        for idx, (_, kind, g1, g2, p1, p2, sh_names, stem) in enumerate(double_cousins, 1):
            rep.write(f"Double/Sesqui Group #{idx} ({kind}): [{g1}] are {kind.lower()} with [{g2}].\n")
            rep.write(f"  Parents 1: {p1[0]} & {p1[1]} | Parents 2: {p2[0]} & {p2[1]}\n")
            rep.write(f"  Shared Ancestors: {', '.join(sh_names)}\n")
            if stem:
                rep.write(f"  Connection from David: {format_person_chain(stem, names)}\n")
            rep.write("\n")

        rep.write("=== DIRECT BLOODLINE COUSIN MARRIAGES (TWICE-APPEARING ANCESTORS) ===\n\n")
        for idx, (_, h, w, apex_nm, rel_lbl, path_h, path_w, stem) in enumerate(blood_marriages, 1):
            hn, wn = names.get(h, h), names.get(w, w)
            rep.write(f"Bloodline Marriage #{idx} ({rel_lbl}): {hn} married {wn} — Common Ancestor(s): {apex_nm}\n")
            if stem:
                rep.write(f"  Connection from David: {format_person_chain(stem, names)}\n")
            rep.write(f"  Line 1 ({hn}): {' -> '.join(names.get(x, x) for x in path_h)}\n")
            rep.write(f"  Line 2 ({wn}): {' -> '.join(names.get(x, x) for x in path_w)}\n\n")
        rep.write("=== CLOSE DUAL RELATIONSHIPS & MARRIAGE LOOPS (<= 2 GENERATIONS APART) ===\n\n")
        for seq_idx, (gspan, cnt, members, stem, closed_loop, verbiage) in enumerate(close_loops, 1):
            print(f"  * Close Loop #{seq_idx} ({cnt} people, {gspan} gen span): {verbiage}", flush=True)
            rep.write(f"Loop #{seq_idx} ({cnt} people, {gspan} gen span): {verbiage}\n")
            if stem:
                rep.write(f"  Connection from David: {format_person_chain(stem, names)}\n")
            rep.write(f"  Exact cycle path:      {format_person_chain(closed_loop, names)}\n\n")
            combined_dot_loops.append((cnt, gspan, members, stem, closed_loop, f"[CLOSE #{seq_idx}] {verbiage}"))

        rep.write("\n=== PEDIGREE COLLAPSE (3+ GENERATIONS TO SHARED ANCESTOR) ===\n\n")
        for seq_idx, (gspan, cnt, members, stem, closed_loop, verbiage) in enumerate(pedigree_loops, 1):
            rep.write(f"Pedigree Loop #{seq_idx} ({cnt} people, {gspan} gen span): {verbiage}\n")
            if stem:
                rep.write(f"  Connection from David: {format_person_chain(stem, names)}\n")
            rep.write(f"  Exact cycle path:      {format_person_chain(closed_loop, names)}\n\n")
            combined_dot_loops.append((cnt, gspan, members, stem, closed_loop, f"[PEDIGREE #{seq_idx}] {verbiage}"))

        rep.write("\n=== FLAGGED / IMPOSSIBLE RELATIONSHIPS FOR HUMAN REVIEW ===\n\n")
        for seq_idx, (gspan, cnt, members, stem, closed_loop, verbiage, anomalies) in enumerate(flagged_loops, 1):
            print(f"  ! Flagged Loop #{seq_idx}: {'; '.join(anomalies)}", flush=True)
            rep.write(f"Flagged Loop #{seq_idx} ({cnt} people, {gspan} gen span): {verbiage}\n")
            for reason in anomalies:
                rep.write(f"  [!] Anomaly:           {reason}\n")
            if stem:
                rep.write(f"  Connection from David: {format_person_chain(stem, names)}\n")
            rep.write(f"  Exact cycle path:      {format_person_chain(closed_loop, names)}\n\n")
            combined_dot_loops.append((cnt, gspan, members, stem, closed_loop, f"[FLAGGED #{seq_idx}: {'; '.join(anomalies)}] {verbiage}"))

    write_loops_dot(LOOPS_DOT, combined_dot_loops, names, sex, years, anchor_xref)
    print(f"[Step 4] DONE! {len(close_loops)} close + {len(pedigree_loops)} pedigree + {len(flagged_loops)} flagged (all graphed in {LOOPS_DOT}).", flush=True)
    print("Render loops SVG with: dot -Tsvg relationship_loops.dot -o relationship_loops.svg", flush=True)

if __name__ == "__main__":
    main()





