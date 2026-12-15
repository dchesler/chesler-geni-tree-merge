import argparse
import html
import os
import re
import subprocess
from collections import deque
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph, find_simple_paths
from anchor_utils import DEFAULT_MAIN_PERSON
from errata_loader import get_custom_nicknames, get_highlight_ids

LAYER_STYLES = [
    ("Gold", "#d97706", "#fef3c7"),
    ("Purple", "#7c3aed", "#ede9fe"),
    ("Green", "#059669", "#d1fae5"),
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
                    if cur == "BIRT" and not birt:
                        birt = val
                    elif cur == "DEAT" and not deat:
                        deat = val
            indis[x] = {"sex": sex, "birt": birt, "deat": deat}
        elif r["tag"] == "FAM":
            husb = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 WIFE @")), None)
            chils = [l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 CHIL @")]
            fams[x] = {"husb": husb, "wife": wife, "chil": chils}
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

def render_connection_svg(svg_path, selected_routes, focal_paths, indis, fams, names, custom_nicks, endpoint_xrefs, focal_xref):
    dot_path = os.path.splitext(svg_path)[0] + ".dot"
    sub_indis, sub_fams = set(), set()

    for _, xrefs in selected_routes:
        for x in xrefs:
            (sub_indis if x.startswith("@I") else sub_fams).add(x)
    for xrefs in focal_paths:
        for x in xrefs:
            (sub_indis if x.startswith("@I") else sub_fams).add(x)

    # Include both parents of every involved FAM so family nodes render with full couple context
    for fx in list(sub_fams):
        f = fams.get(fx, {})
        if f.get("husb"):
            sub_indis.add(f["husb"])
        if f.get("wife"):
            sub_indis.add(f["wife"])

    extra_gold = get_highlight_ids()
    node_layer_fill = {}
    for layer_idx, (_, xrefs) in enumerate(selected_routes):
        _, _, fill_hex = LAYER_STYLES[layer_idx % len(LAYER_STYLES)]
        for x in xrefs:
            if x.startswith("@I") and x not in node_layer_fill:
                node_layer_fill[x] = fill_hex

    with open(dot_path, "w", encoding="utf-8") as out:
        out.write("digraph ConnectionSubgraph {\n")
        out.write("  rankdir=TB;\n")
        out.write("  splines=polyline;\n")
        out.write("  nodesep=0.38;\n")
        out.write("  ranksep=0.55;\n")
        out.write('  node [fontname="Segoe UI, Arial", fontsize=10];\n')
        out.write('  edge [fontname="Segoe UI, Arial", fontsize=8.5];\n\n')

        for ix in sorted(sub_indis):
            nid = ix.strip("@")
            info = indis.get(ix, {"sex": "U", "birt": "", "deat": ""})
            nm = html.escape(get_disp(names, ix, custom_nicks))
            yrs = ""
            if info["birt"] or info["deat"]:
                yrs = f"<BR/><FONT POINT-SIZE='8' COLOR='#475569'>{html.escape(info['birt'])} – {html.escape(info['deat'])}</FONT>"
            sex = info["sex"]
            base_fill = "#e0f2fe" if sex == "M" else ("#fce7f3" if sex == "F" else "#f1f5f9")
            border_col = "#0284c7" if sex == "M" else ("#db2777" if sex == "F" else "#64748b")
            penwidth = "1.4"
            if ix in endpoint_xrefs or ix == focal_xref or nid in extra_gold:
                base_fill = "#fef08a"
                border_col = "#b45309"
                penwidth = "2.6"
            elif ix in node_layer_fill:
                base_fill = node_layer_fill[ix]
                penwidth = "2.0"
            out.write(f'  {nid} [shape=box, style="rounded,filled", fillcolor="{base_fill}", color="{border_col}", penwidth={penwidth}, label=<{nm}{yrs}>];\n')

        out.write("\n")
        for fx in sorted(sub_fams):
            fid = fx.strip("@")
            out.write(f'  {fid} [shape=oval, width=0.28, height=0.20, label="", style=filled, fillcolor="#fef9c3", color="#a16207"];\n')
            f = fams.get(fx, {})
            if f.get("husb") in sub_indis:
                out.write(f'  {f["husb"].strip("@")} -> {fid} [color="#2563eb", arrowhead=none, penwidth=1.2];\n')
            if f.get("wife") in sub_indis:
                out.write(f'  {f["wife"].strip("@")} -> {fid} [color="#db2777", arrowhead=none, penwidth=1.2];\n')
            for ch in f.get("chil", ()):
                if ch in sub_indis:
                    out.write(f'  {fid} -> {ch.strip("@")} [color="#334155", penwidth=1.2];\n')

        # Draw optional focal-person context paths in slate dashed lines
        for f_idx, xrefs in enumerate(focal_paths):
            for step_i in range(0, len(xrefs) - 2, 2):
                u, fam, v = xrefs[step_i], xrefs[step_i + 1], xrefs[step_i + 2]
                rel = step_relation(u, fam, v, fams)
                uid, vid = u.strip("@"), v.strip("@")
                if rel in ("siblings", "spouses"):
                    eid = f'{"sib" if rel == "siblings" else "sp"}_focal_{f_idx}_{step_i}'
                    out.write(f'  {uid} -> {vid} [id="{eid}", constraint=false, style=dashed, color="#64748b", penwidth=1.6, label=" {rel}"];\n')
                else:
                    out.write(f'  {uid} -> {vid} [constraint=false, style=dashed, color="#64748b", penwidth=1.6];\n')

        # Draw selected route overlays in Gold / Purple / Green with numbered step badges
        sib_ports = [("nw", "ne"), ("n", "n"), ("ne", "nw")]
        sp_ports = [("sw", "se"), ("s", "s"), ("se", "sw")]
        for layer_idx, (r_num, xrefs) in enumerate(selected_routes):
            cname, stroke, _ = LAYER_STYLES[layer_idx % len(LAYER_STYLES)]
            step_num = 0
            for step_i in range(0, len(xrefs) - 2, 2):
                step_num += 1
                u, fam, v = xrefs[step_i], xrefs[step_i + 1], xrefs[step_i + 2]
                rel = step_relation(u, fam, v, fams)
                uid, vid = u.strip("@"), v.strip("@")
                lbl = f" R{r_num}.#{step_num}"
                if rel == "siblings":
                    p_a, p_b = sib_ports[layer_idx % 3]
                    eid = f"sib_L{layer_idx}_{step_num}"
                    out.write(f'  {uid}:{p_a} -> {vid}:{p_b} [id="{eid}", constraint=false, color="{stroke}", fontcolor="{stroke}", penwidth=2.3, label="{lbl} (sib)"];\n')
                elif rel == "spouses":
                    p_a, p_b = sp_ports[layer_idx % 3]
                    eid = f"sp_L{layer_idx}_{step_num}"
                    out.write(f'  {uid}:{p_a} -> {vid}:{p_b} [id="{eid}", constraint=false, color="{stroke}", fontcolor="{stroke}", penwidth=2.3, label="{lbl} (m.)"];\n')
                else:
                    out.write(f'  {uid} -> {vid} [constraint=false, color="{stroke}", fontcolor="{stroke}", penwidth=2.3, label="{lbl}"];\n')

        out.write("}\n")

    subprocess.run(["dot", "-Tsvg", dot_path, "-o", svg_path], check=True)
    if os.path.exists("curve_svg_arcs.py"):
        subprocess.run(["python", "curve_svg_arcs.py", svg_path], check=True)
    print(f"\n[SVG] Rendered {dot_path} and {svg_path} ({len(selected_routes)} highlighted route layer(s)).")

def main():
    ap = argparse.ArgumentParser(description="Find deduplicated simple kinship paths between two people, with optional marriage exclusions and SVG rendering.")
    ap.add_argument("--ged", default="merged_geni_master.ged", help="Input GEDCOM file")
    ap.add_argument("--person1", required=True, help="First person (name or @I...@ XREF)")
    ap.add_argument("--person2", required=True, help="Second person (name or @I...@ XREF)")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON, help="Optional focal person to show shortest connections to Person 1 and Person 2 (pass '' to skip)")
    ap.add_argument("--exclude-marriage", action="append", default=[], help="Exclude marriage between two spouses, formatted 'Spouse A, Spouse B' (repeatable)")
    ap.add_argument("--max-hops", type=int, default=16, help="Maximum person-to-person hops to search (default: 16)")
    ap.add_argument("--limit", type=int, default=15, help="Maximum number of distinct routes to print (default: 15)")
    ap.add_argument("--render-svg", default="", help="Output SVG file path (e.g., connection.svg)")
    ap.add_argument("--routes", default="1,2", help="Comma-separated 1-based route numbers to highlight in --render-svg (default: '1,2')")
    ap.add_argument("--include-focal", action="store_true", help="Include --main-person shortest paths to Person 1 and Person 2 inside --render-svg")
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

    filtered_adj = {
        k: [e for e in edges if (e[0] if isinstance(e, tuple) else e) not in blocked_fams]
        for k, edges in adj.items()
        if k not in blocked_fams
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
        print(f"\nRoute #{idx} ({total_hops} total hop{'s' if total_hops != 1 else ''}) — {label}:")
        print("  " + format_bipartite_path(mid, fams, names, custom_nicks))

    if len(unique_paths) > args.limit:
        print(f"\n... truncated ({len(unique_paths) - args.limit} more route(s); increase --limit to view all).")

    if args.render_svg:
        req_nums = [int(x.strip()) for x in args.routes.split(",") if x.strip().isdigit()]
        selected = [(n, unique_paths[n - 1]) for n in req_nums if 1 <= n <= len(unique_paths)]
        if not selected and unique_paths:
            selected = [(1, unique_paths[0])]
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
        )

if __name__ == "__main__":
    main()