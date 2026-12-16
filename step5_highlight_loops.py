import argparse
import os
import re
import subprocess
from collections import defaultdict
from gedcom_io import parse_gedcom
from anchor_utils import resolve_main_context, DEFAULT_MAIN_PERSON
from errata_loader import get_custom_nicknames, get_highlight_ids
from tree_layout import compute_generations, order_rank_nodes
from svg_to_16color_png import svg_to_16color_png

MERGED_GED = "merged_geni_master.ged"
REPORT_TXT = "dual_relationships_report.txt"

# 6 high-contrast colors (excluding black, red, and blue)
ROUTE_PALETTE = [
    ("Gold", "#eab308", "#854d0e"),
    ("Purple", "#7e22ce", "#581c87"),
    ("Green", "#16a34a", "#14532d"),
    ("Orange", "#ea580c", "#7c2d12"),
    ("Cyan", "#0891b2", "#164e63"),
    ("Magenta", "#c026d3", "#701a75"),
]

def norm_name(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s or "")
    s = s.replace("/", " ").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())

def parse_steps(line):
    # Splits on --[rel]--> so names with hyphens or [nicknames] parse cleanly
    chunks = re.split(r"\s+--\[([^\]]+)\]-->\s+", line.strip())
    steps = []
    for i in range(0, len(chunks), 2):
        m = re.search(r"^(.*?)\s+\[(@I[^@]+@)\]\s*$", chunks[i].strip())
        if not m:
            return []
        rel = chunks[i + 1].strip() if (i + 1) < len(chunks) else ""
        steps.append((m.group(1).strip(), m.group(2).strip(), rel))
    return steps

def orient_cycle_consistently(steps, anchors=(), father_first=""):
    if len(steps) < 2:
        return steps
    # Drop closing duplicate if present
    nodes = [(nm, ix) for nm, ix, _ in steps]
    rels = [rel for _, _, rel in steps[:-1]]
    if len(nodes) > 1 and nodes[0][1] == nodes[-1][1]:
        nodes = nodes[:-1]
    n = len(nodes)
    if n == 0 or len(rels) != n:
        return steps

    start_idx = 0
    for anchor in anchors:
        for i, (nm, _) in enumerate(nodes):
            if anchor and anchor in norm_name(nm):
                start_idx = i
                break
        else:
            continue
        break

    rotated_nodes = nodes[start_idx:] + nodes[:start_idx]
    rotated_rels = rels[start_idx:] + rels[:start_idx]

    # Prefer walking through mother first and returning via father if present
    if father_first and len(rotated_nodes) > 1 and father_first in norm_name(rotated_nodes[1][0]):
        rev_nodes = [rotated_nodes[0]] + list(reversed(rotated_nodes[1:]))
        inv_map = {
            "father-child": "child-father", "child-father": "father-child",
            "mother-child": "child-mother", "child-mother": "mother-child",
            "spouses": "spouses", "siblings": "siblings", "related": "related"
        }
        rev_rels = [inv_map.get(r, r) for r in reversed(rotated_rels)]
        rotated_nodes, rotated_rels = rev_nodes, rev_rels

    out = []
    for i in range(n):
        out.append((rotated_nodes[i][0], rotated_nodes[i][1], rotated_rels[i]))
    out.append((rotated_nodes[0][0], rotated_nodes[0][1], ""))
    return out

def parse_report_loops(report_path, anchors=(), father_first=""):
    loops = []
    if not os.path.exists(report_path):
        return loops
    cur = None
    with open(report_path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            m = re.match(r"^Loop #(\d+)\b(?:.*?\((\d+))?", line)
            if m:
                if cur and cur.get("steps"):
                    loops.append(cur)
                cur = {"id": int(m.group(1)), "len": int(m.group(2)) if m.group(2) else len(cur["steps"]), "summary": "", "steps": [], "stem": []}
            elif cur and line.startswith("Summary:"):
                cur["summary"] = line[8:].strip()
            elif cur and line.startswith("Connection from "):
                cur["stem"] = parse_steps(line.split(":", 1)[1].strip())
            elif cur and "-[" in line and "[@I" in line and not cur["steps"]:
                cur["steps"] = orient_cycle_consistently(parse_steps(line), anchors, father_first)
    if cur and cur.get("steps"):
        loops.append(cur)
    return loops

def select_loops(all_loops, spec):
    spec = (spec or "").strip()
    if ":" in spec:
        mode, val = spec.split(":", 1)
        mode = mode.strip().lower()
        if mode == "close":
            ids = [int(x.strip()) for x in val.split(",") if x.strip().isdigit()]
            by_id = {lp["id"]: lp for lp in all_loops}
            return [by_id[i] for i in ids if i in by_id]
        elif mode in ("rhoda_armand", "parents", "top"):
            cnt = int(val.strip()) if val.strip().isdigit() else 6
            # Prefer loops whose stem connects directly to the parents (shortest stem)
            ranked = sorted(all_loops, key=lambda lp: (len(lp["stem"]) if lp["stem"] else 99, lp["len"], lp["id"]))
            return ranked[:cnt]
    ids = [int(x.strip()) for x in spec.split(",") if x.strip().isdigit()]
    if ids:
        by_id = {lp["id"]: lp for lp in all_loops}
        return [by_id[i] for i in ids if i in by_id]
    return all_loops[:6]

def assign_branch_labels_and_colors(selected_loops):
    """
    Order shortest-first, assign 1, 2, 3... when diverging early (<=3 shared prefix steps),
    and group as 4a, 4b... when sharing >=4 prefix steps before branching further out.
    """
    ordered = sorted(selected_loops, key=lambda lp: (lp["len"], lp["id"]))
    groups = []  # list of dict: {"main_num": int, "prefix": list_of_xrefs, "members": [lp, ...]}

    for lp in ordered:
        xrefs = [ix for _, ix, _ in lp["steps"]]
        placed = False
        for grp in groups:
            ref = grp["prefix"]
            shared = 0
            while shared < len(ref) and shared < len(xrefs) and ref[shared] == xrefs[shared]:
                shared += 1
            # Diverges far out if they share >= 4 nodes along the trunk
            if shared >= 4:
                grp["members"].append(lp)
                placed = True
                break
        if not placed:
            groups.append({"main_num": len(groups) + 1, "prefix": xrefs, "members": [lp]})

    labeled = []
    color_idx = 0
    for grp in groups:
        m_list = grp["members"]
        for sub_i, lp in enumerate(m_list):
            code = f"L{grp['main_num']}" if len(m_list) == 1 else f"L{grp['main_num']}{chr(ord('a') + sub_i)}"
            cname, stroke, font_col = ROUTE_PALETTE[color_idx % len(ROUTE_PALETTE)]
            color_idx += 1
            labeled.append((code, cname, stroke, font_col, lp))
    return labeled

def append_legend_svg(src_svg, dst_svg, legend_entries):
    svg = open(src_svg, encoding="utf-8").read()
    svg = re.sub(r'<g id="route_legend"[\s\S]*?</g>\s*</svg>', '</svg>', svg)
    vb = re.search(r'viewBox="([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)"', svg)
    if vb:
        x0, y0, w, h = map(float, vb.groups())
        pad_h = 56.0 + len(legend_entries) * 22.0
        new_h = h + pad_h
        svg = svg.replace(vb.group(0), f'viewBox="{x0} {y0} {w} {new_h}"')
        svg = re.sub(r'height="[0-9.]+pt"', f'height="{new_h}pt"', svg, count=1)

        ly = y0 + h + 16
        lx = x0 + 24
        box_w = min(w - 48, 1250)
        box_h = 38 + len(legend_entries) * 22
        rows = [
            f'<g id="route_legend" transform="translate({lx}, {ly})">',
            f'  <rect x="0" y="0" width="{box_w}" height="{box_h}" rx="10" fill="#f8fafc" stroke="#94a3b8" stroke-width="1.6"/>',
            '  <text x="18" y="26" font-family="Segoe UI, Arial" font-size="15" font-weight="bold" fill="#0f172a">Legend: Highlighted Pedigree Loops (Trunk &amp; Branch Deduplicated)</text>'
        ]
        for idx, (col, txt) in enumerate(legend_entries):
            ry = 50 + idx * 22
            esc_txt = txt.replace("&", "&amp;").replace("->", "&#8594;")
            rows.append(f'  <line x1="18" y1="{ry - 5}" x2="54" y2="{ry - 5}" stroke="{col}" stroke-width="4.2"/>')
            rows.append(f'  <text x="66" y="{ry}" font-family="Segoe UI, Arial" font-size="13.5" fill="#0f172a">{esc_txt}</text>')
        rows.append('</g>\n</svg>')
        svg = svg.replace('</svg>', '\n'.join(rows))
    open(dst_svg, "w", encoding="utf-8").write(svg)

def main():
    ap = argparse.ArgumentParser(description="Render color-coded trunk-and-branch pedigree loops into DOT/SVG/PNG.")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON)
    ap.add_argument("--loops", default="rhoda_armand:6", help="Loop selection spec, e.g. 'rhoda_armand:6' or 'close:1,2,3,4,5,6'")
    ap.add_argument("--out-dot", default="parents_top6_loops.dot")
    ap.add_argument("--legend", action="store_true", help="Append color legend box to SVG")
    ap.add_argument("--png", action="store_true", help="Also render 16-color indexed PNG under --max-kb")
    ap.add_argument("--width", type=int, default=3400, help="Starting PNG width in pixels (default: 3400)")
    ap.add_argument("--max-kb", type=float, default=100.0, help="Maximum PNG size in KB (default: 100)")
    args = ap.parse_args()

    raw_recs = parse_gedcom(MERGED_GED)
    ctx = resolve_main_context(raw_recs, args.main_person)
    custom_nicks = get_custom_nicknames()
    extra_gold = get_highlight_ids()

    dyn_anchors = tuple(norm_name(x) for x in (ctx["mother_name"], ctx["main_name"]) if x)
    f_first = norm_name(ctx["father_name"]).split()[0] if ctx["father_name"] else ""
    all_loops = parse_report_loops(REPORT_TXT, dyn_anchors, f_first)
    selected = select_loops(all_loops, args.loops)
    if not selected:
        raise SystemExit(f"No loops matched --loops '{args.loops}' in {REPORT_TXT}.")

    labeled_loops = assign_branch_labels_and_colors(selected)

    indis, fams = {}, {}
    for r in raw_recs:
        x = r["xref"]
        if not x:
            continue
        if r["tag"] == "INDI":
            nm = next((l[7:].replace("/", "").strip() for l in r["lines"] if l.startswith("1 NAME ")), x)
            if x in custom_nicks:
                nm = custom_nicks[x]
            sex = next((l.split(" ")[2].strip() for l in r["lines"] if l.startswith("1 SEX ")), "U")
            birt, deat, cur = "", "", None
            for l in r["lines"]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1:
                    cur = tag
                elif lvl == 2 and tag == "DATE":
                    ym = re.search(r"\b(\d{4})\b", val)
                    yr = ym.group(1) if ym else val
                    if cur == "BIRT" and not birt:
                        birt = yr
                    elif cur == "DEAT" and not deat:
                        deat = yr
            indis[x] = {"name": nm, "sex": sex, "birt": birt, "deat": deat}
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

    sub_indis = set()
    node_border = {}
    for code, cname, stroke, font_col, lp in labeled_loops:
        for _, ix, _ in lp["steps"]:
            if ix in indis:
                sub_indis.add(ix)
                if ix not in node_border:
                    node_border[ix] = stroke
        for _, ix, _ in lp.get("stem", []):
            if ix in indis:
                sub_indis.add(ix)

    sub_fams = []
    for fx, f in sorted(fams.items()):
        members = [m for m in ([f["husb"], f["wife"]] + f["chil"]) if m in sub_indis]
        if len(members) >= 2:
            sub_fams.append((
                fx,
                f["husb"] if f["husb"] in sub_indis else None,
                f["wife"] if f["wife"] in sub_indis else None,
                [c for c in f["chil"] if c in sub_indis],
                f["marr"],
            ))

    layout_indis = {ix: indis[ix] for ix in sub_indis}
    anchor_ix = ctx["main_xref"] if ctx["main_xref"] in sub_indis else next(iter(sub_indis))
    gen_map = compute_generations(layout_indis, sub_fams, anchor_ix)

    person_ranks = defaultdict(list)
    for ix, g in gen_map.items():
        person_ranks[g].append(ix.strip("@"))
    for g in sorted(person_ranks.keys()):
        person_ranks[g] = order_rank_nodes(person_ranks[g], sub_fams, layout_indis)

    with open(args.out_dot, "w", encoding="utf-8") as out:
        out.write("digraph HighlightedLoops {\n")
        out.write('  graph [rankdir=TB, splines=line, nodesep=0.75, ranksep=1.25, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI Bold", fontsize=11, margin="0.14,0.07"];\n')
        out.write('  edge [fontname="Segoe UI Bold", fontsize=9.5, penwidth=2.2, arrowsize=0.8];\n\n')

        for g in sorted(person_ranks.keys()):
            out.write(f"  // Generation {g:+d}\n")
            for nid in person_ranks[g]:
                ix = f"@{nid}@"
                info = layout_indis[ix]
                yr = f"\\n({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
                lbl = f"{info['name']}{yr}".replace('"', '\\"')
                if ix in (ctx["main_xref"], ctx["father_xref"], ctx["mother_xref"]) or nid in extra_gold:
                    fill, bord, pw = "#fef08a", node_border.get(ix, "#eab308"), "3.2"
                else:
                    fill, bord, pw = "#f8fafc", node_border.get(ix, "#595959"), "2.6"
                out.write(f'  {nid} [label="{lbl}", fillcolor="{fill}", color="{bord}", penwidth={pw}];\n')
            if len(person_ranks[g]) > 1:
                out.write(f"  {{ rank=same; {' '.join(person_ranks[g])} }}\n")
                out.write(f"  {' -> '.join(person_ranks[g])} [style=invis, weight=50];\n")
            out.write("\n")

        for fx, h, w, chils, marr in sub_fams:
            fid = fx.strip("@")
            m_lbl = f"m. {marr}" if marr else "m."
            out.write(f'  {fid} [shape=oval, style=filled, label="{m_lbl}", fontsize=7.5, margin="0.05,0.02", fillcolor="#f8fafc", color="#d4d4d4", penwidth=1.2];\n')
            if h:
                out.write(f'  {h.strip("@")} -> {fid} [dir=none, color="#1d4ed8", penwidth=1.5, weight=10];\n')
            if w:
                out.write(f'  {w.strip("@")} -> {fid} [dir=none, color="#be185d", penwidth=1.5, weight=10];\n')
            for c in chils:
                out.write(f'  {fid} -> {c.strip("@")} [color="#595959", penwidth=1.4, weight=10];\n')

        out.write("\n")
        sib_ports = [":nw", ":n", ":ne"]
        sp_ports = [":sw", ":s", ":se"]
        pc_ports = [(":sw", ":nw"), (":s", ":n"), (":se", ":ne")]
        seen_edges = set()
        legend_entries = []

        for idx_l, (code, cname, stroke, font_col, lp) in enumerate(labeled_loops):
            sib_p = sib_ports[idx_l % 3]
            sp_p = sp_ports[idx_l % 3]
            p_bot, p_top = pc_ports[idx_l % 3]
            steps = lp["steps"]
            summary_txt = lp["summary"] or f"Loop #{lp['id']} ({lp['len']} steps)"
            legend_entries.append((stroke, f"{code} ({cname}, Loop #{lp['id']}): {summary_txt}"))

            for i in range(len(steps) - 1):
                _, u, rel = steps[i]
                _, v, _ = steps[i + 1]
                if u not in sub_indis or v not in sub_indis:
                    continue
                # Trunk-and-branch deduplication: draw shared segments only once
                if (u, v) in seen_edges:
                    continue
                seen_edges.add((u, v))
                uid, vid = u.strip("@"), v.strip("@")
                step_lbl = f" {code}.#{i + 1}"
                if rel == "siblings":
                    out.write(f'  {uid}{sib_p} -> {vid}{sib_p} [id="sib_{idx_l}_{i+1}", dir=forward, color="{stroke}", fontcolor="{font_col}", penwidth=3.2, style=bold, constraint=false, xlabel="{step_lbl}"];\n')
                elif rel == "spouses":
                    out.write(f'  {uid}{sp_p} -> {vid}{sp_p} [id="sp_{idx_l}_{i+1}", dir=forward, color="{stroke}", fontcolor="{font_col}", penwidth=3.2, style=bold, constraint=false, xlabel="{step_lbl}"];\n')
                elif rel in ("father-child", "mother-child", "parent-child"):
                    out.write(f'  {uid}{p_bot} -> {vid}{p_top} [dir=forward, color="{stroke}", fontcolor="{font_col}", penwidth=3.2, style=bold, constraint=false, xlabel="{step_lbl}"];\n')
                else:
                    out.write(f'  {uid}{p_top} -> {vid}{p_bot} [dir=forward, color="{stroke}", fontcolor="{font_col}", penwidth=3.2, style=bold, constraint=false, xlabel="{step_lbl}"];\n')

        out.write("}\n")

    svg_path = os.path.splitext(args.out_dot)[0] + ".svg"
    subprocess.run(["dot", "-Tsvg", args.out_dot, "-o", svg_path], check=True)
    if os.path.exists("curve_svg_arcs.py"):
        subprocess.run(["py", "curve_svg_arcs.py", svg_path], check=True)
    print(f"[Step 5] Rendered {args.out_dot} -> {svg_path} ({len(labeled_loops)} loop(s)).", flush=True)

    if args.legend:
        append_legend_svg(svg_path, svg_path, legend_entries)
        print(f"[Step 5] Appended {len(legend_entries)}-entry legend to {svg_path}.", flush=True)

    if args.png:
        png_path = os.path.splitext(svg_path)[0] + ".png"
        svg_to_16color_png(svg_path, png_path, width_px=args.width, colors=16, max_kb=args.max_kb)

if __name__ == "__main__":
    main()