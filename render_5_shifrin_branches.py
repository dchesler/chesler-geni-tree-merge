import os
import re
import subprocess
from collections import defaultdict
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph
from errata_loader import get_custom_nicknames
from tree_layout import compute_generations, order_rank_nodes

# (Branch Label, Node Fill, Node Border, Edge Stroke, Edge Font, XREF Sequence)
BRANCHES = [
    ("B1", "#fef08a", "#ca8a04", "#eab308", "#92400e", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I5660627899580130165@",
        "@I6000000000455153291@", "@I6000000000455072096@", "@I6000000000455071665@",
        "@I6000000000085140972@"
    ]),
    ("B2", "#f3e8ff", "#6b21a8", "#7e22ce", "#581c87", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I6000000006173572631@",
        "@I6000000006173572762@", "@I6000000006173572938@", "@I5544976553720080826@",
        "@I5544980500060079501@", "@I_PDF_P4_264@", "@I_PDF_P4_73@"
    ]),
    ("B3", "#dcfce7", "#166534", "#15803d", "#14532d", [
        "@I5630138687570101680@", "@I5630132457550125940@", "@I6000000006604355102@",
        "@I6000000006604188436@", "@I6000000006703349004@", "@I6000000006703587005@",
        "@I6000000006705062556@", "@I6000000006705198495@", "@I_PDF_P4_212@",
        "@I_PDF_P4_191@", "@I_PDF_P4_73@"
    ]),
    ("B4", "#ccfbf1", "#0f766e", "#0d9488", "#115e59", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I5630115314440053166@",
        "@I6000000006173572174@", "@I6000000069959349627@", "@I6000000071778245953@",
        "@I6000000071778095298@", "@I6000000037934965860@", "@I6000000037934397471@",
        "@I6000000056652988129@", "@I6000000056829643095@", "@I_PDF_P4_121@",
        "@I_PDF_P4_73@"
    ]),
    ("B5a", "#ffe4e6", "#be123c", "#e11d48", "#881337", [
        "@I5630115314440053166@", "@I6000000010183385827@", "@I6000000008179526684@",
        "@I6000000005086105333@", "@I6000000005085645711@", "@I6000000005086194347@",
        "@I6000000006127161666@", "@I_PDF_P4_778@", "@I_PDF_P4_692@",
        "@I6000000000085140972@"
    ]),
    ("B5b", "#ffedd5", "#c2410c", "#ea580c", "#7c2d12", [
        "@I5630115314440053166@", "@I6000000008917060132@", "@I6000000008923327297@",
        "@I6000000204532004852@", "@I6000000003452736036@", "@I6000000003451123024@",
        "@I6000000003450825810@", "@I_PDF_P4_1128@", "@I_PDF_P4_1126@",
        "@I_PDF_P4_899@", "@I_PDF_P4_3@", "@I6000000000085140972@"
    ]),
]

BRANCH_PRIORITY = [
    "klein", "kohn", "corde", "fuchs", "chesler", "czesler", "feldman", "schiff",
    "shifrin", "schifrin", "shiffrin", "rolnick", "weisberg", "newman", "reiser",
    "fried", "zarin", "trespel", "vinegar", "frankenthal", "alles", "milstein", "sied"
]

def get_disp(names, xref, custom_nicks):
    if custom_nicks and xref in custom_nicks:
        return custom_nicks[xref]
    val = names.get(xref, xref)
    return (val[0] if isinstance(val, (list, tuple)) else val) or xref

def infer_step_rel(u, v, fams):
    for f in fams.values():
        h, w, ch = f["husb"], f["wife"], set(f["chil"])
        if {u, v} == {h, w}:
            return "spouses"
        if u in ch and v in ch:
            return "siblings"
        if (u == h or u == w) and v in ch:
            return "parent-child"
        if u in ch and (v == h or v == w):
            return "child-parent"
    return "related"

def main():
    records = parse_gedcom("merged_geni_master.ged")
    names, _ = build_bipartite_graph(records)
    custom_nicks = get_custom_nicknames()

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
            indis[x] = {"name": get_disp(names, x, custom_nicks), "sex": sex, "birt": birt, "deat": deat}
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

    sub_indis = {ix for _, _, _, _, _, seq in BRANCHES for ix in seq if ix in indis}
    node_style = {}
    for _, fill_hex, bord_hex, _, _, seq in BRANCHES:
        for ix in seq:
            if ix in sub_indis and ix not in node_style:
                node_style[ix] = (fill_hex, bord_hex)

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
    gen_map = compute_generations(layout_indis, sub_fams, "@I5630138687570101680@")

    def prio(ix):
        nm = layout_indis[ix]["name"].lower()
        for idx_b, kw in enumerate(BRANCH_PRIORITY):
            if kw in nm:
                return (idx_b, nm, ix)
        return (len(BRANCH_PRIORITY), nm, ix)

    ordered_indis = {ix: layout_indis[ix] for ix in sorted(layout_indis.keys(), key=prio)}
    person_ranks = defaultdict(list)
    for ix, g in gen_map.items():
        person_ranks[g].append(ix.strip("@"))
    for g in sorted(person_ranks.keys()):
        person_ranks[g] = order_rank_nodes(person_ranks[g], sub_fams, ordered_indis)

    dot_path = "david_to_shifrin_5_branches.dot"
    svg_path = "david_to_shifrin_5_branches.svg"

    with open(dot_path, "w", encoding="utf-8") as out:
        out.write("digraph FiveShifrinConnections {\n")
        out.write('  graph [rankdir=TB, splines=line, nodesep=0.75, ranksep=1.25, fontname="Segoe UI", labelloc="t", label="Five Distinct Connections Between David Scott Chesler & the Shifrin / Schiff Family"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.14,0.07"];\n')
        out.write('  edge [fontname="Segoe UI", fontsize=8.5, penwidth=2.2, arrowsize=0.8];\n\n')

        for g in sorted(person_ranks.keys()):
            out.write(f"  // Generation {g:+d}\n")
            for nid in person_ranks[g]:
                ix = f"@{nid}@"
                info = layout_indis[ix]
                yr = f"\\n({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
                lbl = f"{info['name']}{yr}".replace('"', '\\"')
                if ix == "@I5630138687570101680@":
                    fill, bord, pw = "#fef08a", "#b45309", "3.4"
                else:
                    fill, bord = node_style.get(ix, ("#f1f5f9", "#64748b"))
                    pw = "2.6"
                out.write(f'  {nid} [label="{lbl}", fillcolor="{fill}", color="{bord}", penwidth={pw}];\n')
            if len(person_ranks[g]) > 1:
                out.write(f"  {{ rank=same; {' '.join(person_ranks[g])} }}\n")
                out.write(f"  {' -> '.join(person_ranks[g])} [style=invis, weight=50];\n")
            out.write("\n")

        # Subtle background structural tree lines so the colored route tracings stand out
        for fx, h, w, chils, marr in sub_fams:
            fid = fx.strip("@")
            m_lbl = f"m. {marr}" if marr else "m."
            out.write(f'  {fid} [shape=oval, style=filled, label="{m_lbl}", fontsize=7.5, margin="0.05,0.02", fillcolor="#f8fafc", color="#cbd5e1", penwidth=1.2];\n')
            if h:
                out.write(f'  {h.strip("@")} -> {fid} [dir=none, color="#cbd5e1", penwidth=1.4, weight=10];\n')
            if w:
                out.write(f'  {w.strip("@")} -> {fid} [dir=none, color="#cbd5e1", penwidth=1.4, weight=10];\n')
            for c in chils:
                out.write(f'  {fid} -> {c.strip("@")} [color="#cbd5e1", penwidth=1.4, weight=10];\n')

        # Colored step-by-step route tracings across all 5 branches
        out.write("\n")
        sib_ports = [":nw", ":n", ":ne"]
        sp_ports = [":sw", ":s", ":se"]
        pc_ports = [(":sw", ":nw"), (":s", ":n"), (":se", ":ne")]
        seen_edges = set()

        for b_idx, (b_code, _, _, edge_col, font_col, seq) in enumerate(BRANCHES):
            sib_p = sib_ports[b_idx % 3]
            sp_p = sp_ports[b_idx % 3]
            p_bot, p_top = pc_ports[b_idx % 3]
            step_num = 0
            for i in range(len(seq) - 1):
                u, v = seq[i], seq[i + 1]
                if u not in sub_indis or v not in sub_indis:
                    continue
                step_num += 1
                if (u, v) in seen_edges:
                    continue
                seen_edges.add((u, v))
                rel = infer_step_rel(u, v, fams)
                uid, vid = u.strip("@"), v.strip("@")
                lbl = f" {b_code}.#{step_num}"
                if rel == "siblings":
                    out.write(f'  {uid}{sib_p} -> {vid}{sib_p} [id="sib_{b_idx}_{step_num}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                elif rel == "spouses":
                    out.write(f'  {uid}{sp_p} -> {vid}{sp_p} [id="sp_{b_idx}_{step_num}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                elif rel == "parent-child":
                    out.write(f'  {uid}{p_bot} -> {vid}{p_top} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')
                else:
                    out.write(f'  {uid}{p_top} -> {vid}{p_bot} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel="{lbl}"];\n')

        out.write("}\n")

    subprocess.run(["dot", "-Tsvg", dot_path, "-o", svg_path], check=True)
    if os.path.exists("curve_svg_arcs.py"):
        subprocess.run(["python", "curve_svg_arcs.py", svg_path], check=True)
    print(f"[SVG] Rendered {svg_path} with full color route tracings across all 5 branches.")

if __name__ == "__main__":
    main()