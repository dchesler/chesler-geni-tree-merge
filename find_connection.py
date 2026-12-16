import argparse
import html
import os
import re
import subprocess
from collections import defaultdict, deque
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph, find_simple_paths
from anchor_utils import DEFAULT_MAIN_PERSON
from errata_loader import get_custom_nicknames, get_highlight_ids
from tree_layout import compute_generations, order_rank_nodes

LAYER_STYLES = [
    ("Gold", "#fff59d", "#d97706", "#eab308", "#92400e"),
    ("Purple", "#f3e8ff", "#6b21a8", "#7e22ce", "#581c87"),
    ("Green", "#dcfce7", "#166534", "#15803d", "#14532d"),
]

def get_disp(names, xref, custom_nicks=None):
    if custom_nicks and xref in custom_nicks:
        return custom_nicks[xref]
    val = names.get(xref, xref)
    if isinstance(val, (list, tuple)):
        return val[0] if val else xref
    return val or xref

def norm_name(s):
    if isinstance(s, (list, tuple)):
        s = s[0] if s else ""
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s or ""))
    s = s.replace("/", " ").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())

def resolve_person(query, records, names):
    q = query.strip()
    if q.startswith("@I") and q.endswith("@"):
        if q in names:
            return [q]
        raise SystemExit(f"XREF '{q}' not found in GEDCOM.")
    qn = norm_name(q)
    q_toks = set(qn.split())
    exact, subset = [], []
    for r in records:
        if r["tag"] != "INDI" or not r["xref"]:
            continue
        ix = r["xref"]
        all_names = [l[7:].strip() for l in r["lines"] if l.startswith("1 NAME ")]
        val = names.get(ix)
        if isinstance(val, (list, tuple)):
            all_names.extend(val)
        elif val:
            all_names.append(val)
        norms = [norm_name(n) for n in all_names if n]
        if any(n == qn for n in norms):
            exact.append(ix)
        elif q_toks and any(q_toks.issubset(set(n.split())) for n in norms):
            subset.append(ix)
    matches = exact if exact else subset
    if not matches:
        raise SystemExit(f"No person matching '{query}' found.")
    return sorted(set(matches))

def parse_details(records):
    indis, fams = {}, {}
    for r in records:
        x = r["xref"]
        if not x:
            continue
        if r["tag"] == "INDI":
            sex, birt, deat = "U", "", ""
            cur = None
            for l in r["lines"]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1:
                    cur = tag
                    if tag == "SEX":
                        sex = val
                elif lvl == 2 and tag == "DATE":
                    ym = re.search(r"\b(\d{4})\b", val)
                    yr = ym.group(1) if ym else val
                    if cur == "BIRT" and not birt:
                        birt = yr
                    elif cur == "DEAT" and not deat:
                        deat = yr
            indis[x] = {"sex": sex, "birt": birt, "deat": deat}
        elif r["tag"] == "FAM":
            husb = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 WIFE @")), None)
            chils = [l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 CHIL @")]
            marr, mode = "", None
            for l in r["lines"]:
                if l.startswith("1 MARR"):
                    mode = "MARR"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "MARR" and not marr:
                    ym = re.search(r"\b(\d{4})\b", l[7:])
                    marr = ym.group(1) if ym else ""
            fams[x] = {"husb": husb, "wife": wife, "chil": chils, "marr": marr}
    return indis, fams

def find_marriage_fams(sp1_xrefs, sp2_xrefs, fams):
    s1, s2 = set(sp1_xrefs), set(sp2_xrefs)
    return {
        fx for fx, f in fams.items()
        if (f["husb"] in s1 and f["wife"] in s2) or (f["husb"] in s2 and f["wife"] in s1)
    }

def step_relation(u, fam_xref, v, fams):
    f = fams.get(fam_xref, {})
    h, w, ch = f.get("husb"), f.get("wife"), set(f.get("chil", ()))
    u_role = "husb" if u == h else ("wife" if u == w else ("chil" if u in ch else ""))
    v_role = "husb" if v == h else ("wife" if v == w else ("chil" if v in ch else ""))
    if {u_role, v_role} == {"husb", "wife"}:
        return "spouses"
    if u_role == "chil" and v_role == "chil":
        return "siblings"
    if u_role == "chil" and v_role == "husb":
        return "child-father"
    if u_role == "chil" and v_role == "wife":
        return "child-mother"
    if u_role == "husb" and v_role == "chil":
        return "father-child"
    if u_role == "wife" and v_role == "chil":
        return "mother-child"
    return "related"

def format_bipartite_path(xrefs, fams, names, custom_nicks=None):
    parts = [f"{get_disp(names, xrefs[0], custom_nicks)} [{xrefs[0]}]"]
    for i in range(0, len(xrefs) - 2, 2):
        u, fam, v = xrefs[i], xrefs[i + 1], xrefs[i + 2]
        rel = step_relation(u, fam, v, fams)
        parts.append(f"--[{rel}]--> {get_disp(names, v, custom_nicks)} [{v}]")
    return " ".join(parts)

def shortest_connection(adj, start, goal):
    if start == goal:
        return [start]
    q = deque([(start, [start])])
    seen = {start}
    while q:
        cur, path = q.popleft()
        for item in adj.get(cur, ()):
            nxt = item[0] if isinstance(item, tuple) else item
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            q.append((nxt, new_path))
    return None

def deduplicate_and_factor(raw_paths):
    fam_seen = set()
    unique_xref_paths = []
    for p in raw_paths:
        xrefs = [(n[0] if isinstance(n, tuple) else n) for n in p]
        fam_sig = tuple(x for x in xrefs if x.startswith("@F"))
        if fam_sig not in fam_seen:
            fam_seen.add(fam_sig)
            unique_xref_paths.append(xrefs)

    if len(unique_xref_paths) <= 1:
        return [], [], unique_xref_paths

    pref = list(unique_xref_paths[0])
    for xp in unique_xref_paths[1:]:
        i = 0
        while i < len(pref) and i < len(xp) and pref[i] == xp[i]:
            i += 1
        pref = pref[:i]
    if pref and pref[-1].startswith("@F"):
        pref = pref[:-1]

    suff = list(unique_xref_paths[0])
    for xp in unique_xref_paths[1:]:
        i = 1
        while i <= len(suff) and i <= len(xp) and suff[-i] == xp[-i]:
            i += 1
        suff = suff[len(suff) - i + 1:] if i > 1 else []
    if suff and suff[0].startswith("@F"):
        suff = suff[1:]

    return pref, suff, unique_xref_paths

def render_connection_svg(svg_path, selected_routes, focal_paths, indis, fams, names, custom_nicks, endpoint_xrefs, focal_xref, branch_order=None, p1_xref=None, p2_xref=None):
    dot_path = os.path.splitext(svg_path)[0] + ".dot"
    sub_indis, sub_fams = set(), set()

    for _, xrefs in selected_routes:
        for x in xrefs:
            (sub_indis if x.startswith("@I") else sub_fams).add(x)
    for xrefs in focal_paths:
        for x in xrefs:
            (sub_indis if x.startswith("@I") else sub_fams).add(x)

    # Expand every involved FAM to include both spouses so couple context matches the full family tree
    for fx in list(sub_fams):
        f = fams.get(fx, {})
        if f.get("husb"):
            sub_indis.add(f["husb"])
        if f.get("wife"):
            sub_indis.add(f["wife"])

    # Compute generational tiers & family-cluster horizontal ordering using tree_layout.py
    layout_indis = {
        ix: {
            "name": get_disp(names, ix, custom_nicks),
            "sex": indis.get(ix, {}).get("sex", "U"),
            "birt": indis.get(ix, {}).get("birt", ""),
            "deat": indis.get(ix, {}).get("deat", ""),
        }
        for ix in sub_indis
    }
    layout_fams = [
        (
            fx,
            fams[fx]["husb"] if fams[fx]["husb"] in sub_indis else None,
            fams[fx]["wife"] if fams[fx]["wife"] in sub_indis else None,
            [c for c in fams[fx]["chil"] if c in sub_indis],
            fams[fx].get("marr", ""),
        )
        for fx in sorted(sub_fams)
        if fx in fams
    ]

    anchor = focal_xref if (focal_xref in sub_indis) else next(iter(endpoint_xrefs), next(iter(sub_indis)))
    gen_map = compute_generations(layout_indis, layout_fams, anchor)

    # Order layout_indis so Person 1's branch (and optional --branch-order keywords) are visited leftmost
    def _branch_priority(ix):
        nm_low = layout_indis[ix]["name"].lower()
        if branch_order:
            for idx_b, kw in enumerate(branch_order):
                if kw in nm_low:
                    return (idx_b, nm_low, ix)
            return (len(branch_order), nm_low, ix)
        if ix == p1_xref:
            return (0, nm_low, ix)
        if ix == p2_xref:
            return (2, nm_low, ix)
        return (1, nm_low, ix)

    ordered_layout_indis = {ix: layout_indis[ix] for ix in sorted(layout_indis.keys(), key=_branch_priority)}

    person_ranks = defaultdict(list)
    for ix, g in gen_map.items():
        person_ranks[g].append(ix.strip("@"))
    for g in sorted(person_ranks.keys()):
        person_ranks[g] = order_rank_nodes(person_ranks[g], layout_fams, ordered_layout_indis)

    extra_gold = get_highlight_ids()
    node_layer_style = {}
    for layer_idx, (_, xrefs) in enumerate(selected_routes):
        _, fill_hex, bord_hex, _, _ = LAYER_STYLES[layer_idx % len(LAYER_STYLES)]
        for x in xrefs:
            if x.startswith("@I") and x not in node_layer_style:
                node_layer_style[x] = (fill_hex, bord_hex)

    with open(dot_path, "w", encoding="utf-8") as out:
        out.write('digraph ConnectionExcerpt {\n')
        out.write('  graph [rankdir=TB, splines=line, nodesep=0.75, ranksep=1.25, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.14,0.07"];\n')
        out.write('  edge [fontname="Segoe UI", fontsize=9, penwidth=2.4, arrowsize=0.8];\n\n')

        # Write INDI nodes grouped by generational rank (family-tree excerpt layout)
        for g in sorted(person_ranks.keys()):
            out.write(f"  // Generation {g:+d}\n")
            for nid in person_ranks[g]:
                ix = f"@{nid}@"
                info = layout_indis[ix]
                yr = f"\\n({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
                lbl = f"{info['name']}{yr}".replace('"', '\\"')
                if ix in endpoint_xrefs or ix == focal_xref or nid in extra_gold:
                    fill, bord, pw = "#fef08a", "#ca8a04", "3.0"
                elif ix in node_layer_style:
                    fill, bord = node_layer_style[ix]
                    pw = "3.0"
                else:
                    fill = "#ffe4ec" if info["sex"] == "F" else ("#dceeff" if info["sex"] == "M" else "#f2f2f2")
                    bord, pw = "#888888", "1.4"
                out.write(f'  {nid} [label="{lbl}", fillcolor="{fill}", color="{bord}", penwidth={pw}];\n')
            if len(person_ranks[g]) > 1:
                out.write(f"  {{ rank=same; {' '.join(person_ranks[g])} }}\n")
                out.write(f"  {' -> '.join(person_ranks[g])} [style=invis, weight=50];\n")
            out.write("\n")

        # Write structural family tree edges (blue husband, pink wife, charcoal child)
        for fx, h, w, chils, marr in layout_fams:
            fid = fx.strip("@")
            m_lbl = f"m. {marr}" if marr else "married"
            out.write(f'  {fid} [shape=oval, style=filled, label="{m_lbl}", fontsize=8, margin="0.06,0.03", fillcolor="#fffbe6", color="#b59a3b", penwidth=2.0];\n')
            if h:
                out.write(f'  {h.strip("@")} -> {fid} [dir=none, color="#1d4ed8", penwidth=2.6, weight=10];\n')
            if w:
                out.write(f'  {w.strip("@")} -> {fid} [dir=none, color="#be185d", penwidth=2.6, weight=10];\n')
            for c in chils:
                out.write(f'  {fid} -> {c.strip("@")} [color="#1f2937", penwidth=2.4, weight=10];\n')

        out.write("\n")
        # Draw optional focal-person context paths using curved sibling/spouse ports
        for f_idx, xrefs in enumerate(focal_paths):
            for step_i in range(0, len(xrefs) - 2, 2):
                u, fam, v = xrefs[step_i], xrefs[step_i + 1], xrefs[step_i + 2]
                rel = step_relation(u, fam, v, fams)
                uid, vid = u.strip("@"), v.strip("@")
                if rel == "siblings":
                    out.write(f'  {uid}:n -> {vid}:n [id="sib_focal_{f_idx}_{step_i}", dir=forward, color="#d97706", fontcolor="#b45309", penwidth=2.8, style=dashed, constraint=false, xlabel=" {rel}"];\n')
                elif rel == "spouses":
                    out.write(f'  {uid}:s -> {vid}:s [id="sp_focal_{f_idx}_{step_i}", dir=forward, color="#d97706", fontcolor="#b45309", penwidth=2.8, style=dashed, constraint=false, xlabel=" {rel}"];\n')
                elif rel in ("father-child", "mother-child"):
                    out.write(f'  {uid}:s -> {vid}:n [dir=forward, color="#d97706", fontcolor="#b45309", penwidth=2.8, style=dashed, constraint=false, xlabel=" {rel}"];\n')
                else:
                    out.write(f'  {uid}:n -> {vid}:s [dir=forward, color="#d97706", fontcolor="#b45309", penwidth=2.8, style=dashed, constraint=false, xlabel=" {rel}"];\n')

        out.write("\n")
        # Draw selected route overlays using the exact step5_highlight_loops.py curved-arc port convention
        sp_ports = [":sw", ":s", ":se"]
        sib_ports = [":nw", ":n", ":ne"]
        pc_ports = [(":sw", ":nw"), (":s", ":n"), (":se", ":ne")]
        for layer_idx, (r_num, xrefs) in enumerate(selected_routes):
            _, _, _, edge_col, font_col = LAYER_STYLES[layer_idx % len(LAYER_STYLES)]
            sp_p, sib_p = sp_ports[layer_idx % 3], sib_ports[layer_idx % 3]
            p_bot, p_top = pc_ports[layer_idx % 3]
            step_num = 0
            for step_i in range(0, len(xrefs) - 2, 2):
                step_num += 1
                u, fam, v = xrefs[step_i], xrefs[step_i + 1], xrefs[step_i + 2]
                rel = step_relation(u, fam, v, fams)
                uid, vid = u.strip("@"), v.strip("@")
                lbl = f" R{r_num}.#{step_num}: {rel}"
                if rel == "siblings":
                    out.write(f'  {uid}{sib_p} -> {vid}{sib_p} [id="sib_{layer_idx}_{step_num}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                elif rel == "spouses":
                    out.write(f'  {uid}{sp_p} -> {vid}{sp_p} [id="sp_{layer_idx}_{step_num}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                elif rel in ("father-child", "mother-child"):
                    out.write(f'  {uid}{p_bot} -> {vid}{p_top} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                else:
                    out.write(f'  {uid}{p_top} -> {vid}{p_bot} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')

        out.write("}\n")

    subprocess.run(["dot", "-Tsvg", dot_path, "-o", svg_path], check=True)
    if os.path.exists("curve_svg_arcs.py"):
        subprocess.run(["python", "curve_svg_arcs.py", svg_path], check=True)
    print(f"\n[SVG] Rendered generational excerpt {dot_path} -> {svg_path} ({len(selected_routes)} highlighted route layer(s)).")

def main():
    ap = argparse.ArgumentParser(description="Find deduplicated simple kinship paths between two people, with optional marriage exclusions and SVG rendering.")
    ap.add_argument("--ged", default="merged_geni_master.ged", help="Input GEDCOM file")
    ap.add_argument("--person1", required=True, help="First person (name or @I...@ XREF)")
    ap.add_argument("--person2", required=True, help="Second person (name or @I...@ XREF)")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON, help="Optional focal person to show shortest connections to Person 1 and Person 2 (pass '' to skip)")
    ap.add_argument("--exclude-marriage", action="append", default=[], help="Exclude marriage between two spouses, formatted 'Spouse A, Spouse B' (repeatable)")
    ap.add_argument("--exclude-person", action="append", default=[], help="Exclude any path passing through a specific person (name or @I...@ XREF, repeatable)")
    ap.add_argument("--exclude-surname", action="append", default=[], help="Exclude any path passing through a surname substring (e.g., 'Chesler', repeatable)")
    ap.add_argument("--max-hops", type=int, default=16, help="Maximum person-to-person hops to search (default: 16)")
    ap.add_argument("--limit", type=int, default=15, help="Maximum number of distinct routes to print (default: 15)")
    ap.add_argument("--render-svg", default="", help="Output SVG file path (e.g., connection.svg)")
    ap.add_argument("--routes", default="1,2", help="Comma-separated 1-based route numbers to highlight in --render-svg (default: '1,2')")
    ap.add_argument("--include-focal", action="store_true", help="Include --main-person shortest paths to Person 1 and Person 2 inside --render-svg")
    ap.add_argument("--branch-order", default="", help="Comma-separated left-to-right surname/branch priority (e.g., 'Klein,Corde,Chesler,Shifrin,Feldman')")
    args = ap.parse_args()

    records = parse_gedcom(args.ged)
    names, adj = build_bipartite_graph(records)
    indis, fams = parse_details(records)
    custom_nicks = get_custom_nicknames()

    p1_list = resolve_person(args.person1, records, names)
    p2_list = resolve_person(args.person2, records, names)
    if len(p1_list) > 1:
        print(f"Note: '{args.person1}' matched {len(p1_list)} profiles ({', '.join(p1_list)}); using {p1_list[0]}.")
    if len(p2_list) > 1:
        print(f"Note: '{args.person2}' matched {len(p2_list)} profiles ({', '.join(p2_list)}); using {p2_list[0]}.")
    p1, p2 = p1_list[0], p2_list[0]

    blocked_fams = set()
    for pair_str in args.exclude_marriage:
        if "," not in pair_str:
            raise SystemExit(f"--exclude-marriage must be 'Spouse A, Spouse B', got: '{pair_str}'")
        s_a, s_b = [x.strip() for x in pair_str.split(",", 1)]
        xa = resolve_person(s_a, records, names)
        xb = resolve_person(s_b, records, names)
        mfams = find_marriage_fams(xa, xb, fams)
        if not mfams:
            print(f"Warning: No marriage FAM found between '{s_a}' and '{s_b}'.")
        else:
            print(f"Excluding marriage FAM(s) between {s_a} and {s_b}: {', '.join(sorted(mfams))}")
            blocked_fams |= mfams

    focal_xref = None
    focal_paths = []
    if args.main_person and args.main_person.strip():
        mp_list = resolve_person(args.main_person, records, names)
        focal_xref = mp_list[0]
        print(f"\n=== Focal Context ({get_disp(names, focal_xref, custom_nicks)} [{focal_xref}]) ===")
        for label, target in [("Person 1", p1), ("Person 2", p2)]:
            sp = shortest_connection(adj, focal_xref, target)
            if sp:
                focal_paths.append(sp)
                hops = (len(sp) - 1) // 2
                print(f"  To {label} ({get_disp(names, target, custom_nicks)}, {hops} hop{'s' if hops != 1 else ''}): {format_bipartite_path(sp, fams, names, custom_nicks)}")
            else:
                print(f"  To {label} ({get_disp(names, target, custom_nicks)}): No connection found.")

    blocked_indis = set()
    for ep in args.exclude_person:
        for ix in resolve_person(ep, records, names):
            if ix not in (p1, p2):
                blocked_indis.add(ix)
    for es in args.exclude_surname:
        es_low = es.strip().lower()
        if es_low:
            for ix in names:
                if ix.startswith("@I") and ix not in (p1, p2) and es_low in norm_name(get_disp(names, ix, custom_nicks)):
                    blocked_indis.add(ix)

    if blocked_indis:
        print(f"Excluding {len(blocked_indis)} intermediate profile(s) matching --exclude-person / --exclude-surname.")

    blocked_nodes = blocked_fams | blocked_indis
    filtered_adj = {
        k: [e for e in edges if (e[0] if isinstance(e, tuple) else e) not in blocked_nodes]
        for k, edges in adj.items()
        if k not in blocked_nodes
    }
    raw_paths = find_simple_paths(filtered_adj, p1, p2, max_edges=args.max_hops * 2)
    pref, suff, unique_paths = deduplicate_and_factor(raw_paths)

    print(f"\n=== Distinct Routes Between {get_disp(names, p1, custom_nicks)} [{p1}] and {get_disp(names, p2, custom_nicks)} [{p2}] ({len(unique_paths)} unique route(s) from {len(raw_paths)} raw paths) ===")
    if len(pref) >= 3:
        print(f"\nShared Prefix Stem ({(len(pref)-1)//2} hops):")
        print("  " + format_bipartite_path(pref, fams, names, custom_nicks))
    if len(suff) >= 3:
        print(f"\nShared Suffix Stem ({(len(suff)-1)//2} hops):")
        print("  " + format_bipartite_path(suff, fams, names, custom_nicks))

    for idx, xp in enumerate(unique_paths[:args.limit], 1):
        total_hops = (len(xp) - 1) // 2
        start_i = max(0, len(pref) - 1) if len(pref) >= 3 else 0
        end_i = (len(xp) - len(suff) + 1) if len(suff) >= 3 else len(xp)
        mid = xp[start_i:end_i] if end_i > start_i else xp
        label = "Bridge Segment" if (len(pref) >= 3 or len(suff) >= 3) else "Full Path"
        print(f"\nRoute #{idx} ({total_hops} total hop{'s' if total_hops != 1 else ''}) Ã¢â‚¬â€ {label}:")
        print("  " + format_bipartite_path(mid, fams, names, custom_nicks))

    if len(unique_paths) > args.limit:
        print(f"\n... truncated ({len(unique_paths) - args.limit} more route(s); increase --limit to view all).")

    if args.render_svg:
        req_nums = [int(x.strip()) for x in args.routes.split(",") if x.strip().isdigit()]
        selected = [(n, unique_paths[n - 1]) for n in req_nums if 1 <= n <= len(unique_paths)]
        if not selected and unique_paths:
            selected = [(1, unique_paths[0])]
        b_order = [b.strip().lower() for b in args.branch_order.split(",") if b.strip()]
        render_connection_svg(
            args.render_svg,
            selected,
            focal_paths if args.include_focal else [],
            indis,
            fams,
            names,
            custom_nicks,
            {p1, p2},
            focal_xref if args.include_focal else None,
            branch_order=b_order,
            p1_xref=p1,
            p2_xref=p2,
        )

if __name__ == "__main__":
    main()