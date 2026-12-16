import html
import os
import re
import subprocess
from collections import defaultdict
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph
from errata_loader import get_custom_nicknames, get_highlight_ids
from tree_layout import compute_generations, order_rank_nodes

BRANCHES = [
    ("1. Aunt Seena & Bella Schiff", "#fef08a", "#d97706", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I5660627899580130165@",
        "@I6000000000455153291@", "@I6000000000455072096@", "@I6000000000455071665@",
        "@I6000000000085140972@"
    ]),
    ("2. Great-Uncle Yankle & Sarah (Shifrin) Czesler", "#f3e8ff", "#7e22ce", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I6000000006173572631@",
        "@I6000000006173572762@", "@I6000000006173572938@", "@I5544976553720080826@",
        "@I5544980500060079501@", "@I_PDF_P4_264@", "@I_PDF_P4_73@"
    ]),
    ("3. Mother Rhoda, Sam Klein & Helen (Siskind) Fuchs", "#dcfce7", "#15803d", [
        "@I5630138687570101680@", "@I5630132457550125940@", "@I6000000006604355102@",
        "@I6000000006604188436@", "@I6000000006703349004@", "@I6000000006703587005@",
        "@I6000000006705062556@", "@I6000000006705198495@", "@I_PDF_P4_212@",
        "@I_PDF_P4_191@", "@I_PDF_P4_73@"
    ]),
    ("4. Grandmother Rose Zarin -> Fried/Reiser/Rolnick -> Rose Shiffrin", "#e0f2fe", "#0369a1", [
        "@I5630138687570101680@", "@I6000000006173572613@", "@I5630115314440053166@",
        "@I6000000006173572174@", "@I6000000069959349627@", "@I6000000071778245953@",
        "@I6000000071778095298@", "@I6000000037934965860@", "@I6000000037934397471@",
        "@I6000000056652988129@", "@I6000000056829643095@", "@I_PDF_P4_121@",
        "@I_PDF_P4_73@"
    ]),
    ("5A. Rose Zarin's Brother Sam -> Vinegar/Frankenthal -> Yetta Shifrin", "#ffe4e6", "#be123c", [
        "@I5630115314440053166@", "@I6000000010183385827@", "@I6000000008179526684@",
        "@I6000000005086105333@", "@I6000000005085645711@", "@I6000000005086194347@",
        "@I6000000006127161666@", "@I_PDF_P4_778@", "@I_PDF_P4_692@",
        "@I6000000000085140972@"
    ]),
    ("5B. Rose Zarin's Sister Anna -> Alles/Milstein/Sied -> Hyman Shifrin", "#ffedd5", "#c2410c", [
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

def main():
    records = parse_gedcom("merged_geni_master.ged")
    names, _ = build_bipartite_graph(records)
    custom_nicks = get_custom_nicknames()
    extra_gold = get_highlight_ids()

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

    sub_indis = {ix for _, _, _, seq in BRANCHES for ix in seq if ix in indis}
    node_style = {}
    for _, fill_hex, stroke_hex, seq in BRANCHES:
        for ix in seq:
            if ix in sub_indis and ix not in node_style:
                node_style[ix] = (fill_hex, stroke_hex)

    # Include connecting FAMs where at least 2 involved individuals appear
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
        out.write('  graph [rankdir=TB, splines=line, nodesep=0.65, ranksep=1.2, fontname="Segoe UI", labelloc="t", label="Five Distinct Connections Between David Scott Chesler & the Shifrin / Schiff Family"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.14,0.07"];\n')
        out.write('  edge [fontname="Segoe UI", fontsize=8.5, penwidth=2.2, arrowsize=0.8];\n\n')

        for g in sorted(person_ranks.keys()):
            out.write(f"  // Generation {g:+d}\n")
            for nid in person_ranks[g]:
                ix = f"@{nid}@"
                info = layout_indis[ix]
                yr = f"\\n({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
                lbl = f"{info['name']}{yr}".replace('"', '\\"')
                if ix == "@I5630138687570101680@" or "shifrin" in info["name"].lower() or "schifrin" in info["name"].lower() or "shiffrin" in info["name"].lower() or "schiff" in info["name"].lower():
                    fill, bord = node_style.get(ix, ("#fef08a", "#b45309"))
                    pw = "3.0"
                else:
                    fill, bord = node_style.get(ix, ("#f1f5f9", "#64748b"))
                    pw = "2.0"
                out.write(f'  {nid} [label="{lbl}", fillcolor="{fill}", color="{bord}", penwidth={pw}];\n')
            if len(person_ranks[g]) > 1:
                out.write(f"  {{ rank=same; {' '.join(person_ranks[g])} }}\n")
                out.write(f"  {' -> '.join(person_ranks[g])} [style=invis, weight=50];\n")
            out.write("\n")

        for fx, h, w, chils, marr in sub_fams:
            fid = fx.strip("@")
            m_lbl = f"m. {marr}" if marr else "married"
            out.write(f'  {fid} [shape=oval, style=filled, label="{m_lbl}", fontsize=8, margin="0.06,0.03", fillcolor="#fffbe6", color="#b59a3b", penwidth=1.8];\n')
            if h:
                out.write(f'  {h.strip("@")} -> {fid} [dir=none, color="#1d4ed8", penwidth=2.4, weight=10];\n')
            if w:
                out.write(f'  {w.strip("@")} -> {fid} [dir=none, color="#be185d", penwidth=2.4, weight=10];\n')
            for c in chils:
                out.write(f'  {fid} -> {c.strip("@")} [color="#1f2937", penwidth=2.2, weight=10];\n')

        # Draw sibling links between same-generation siblings on the paths so curved arcs connect them cleanly
        out.write("\n")
        sib_idx = 0
        for b_idx, (_, _, stroke_hex, seq) in enumerate(BRANCHES):
            for i in range(len(seq) - 1):
                u, v = seq[i], seq[i + 1]
                if u in sub_indis and v in sub_indis and gen_map.get(u) == gen_map.get(v):
                    # Check if they share a parent FAM (siblings) rather than being spouses
                    is_spouse = any((f["husb"] == u and f["wife"] == v) or (f["husb"] == v and f["wife"] == u) for f in fams.values())
                    if not is_spouse:
                        sib_idx += 1
                        out.write(f'  {u.strip("@")}:n -> {v.strip("@")}:n [id="sib_B{b_idx}_{sib_idx}", dir=both, color="{stroke_hex}", fontcolor="{stroke_hex}", penwidth=2.6, constraint=false, xlabel=" siblings"];\n')

        out.write("}\n")

    subprocess.run(["dot", "-Tsvg", dot_path, "-o", svg_path], check=True)
    if os.path.exists("curve_svg_arcs.py"):
        subprocess.run(["python", "curve_svg_arcs.py", svg_path], check=True)
    print(f"[SVG] Rendered {svg_path} ({len(sub_indis)} people across all 5 Shifrin branches).")

if __name__ == "__main__":
    main()