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

    with open(REPORT_TXT, "w", encoding="utf-8") as rep:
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

