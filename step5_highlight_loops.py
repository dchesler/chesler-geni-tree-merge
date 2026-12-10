import argparse
import os
import re
from gedcom_io import parse_gedcom
from anchor_utils import resolve_main_context, DEFAULT_MAIN_PERSON

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
REPORT_TXT = os.path.join(INPUT_DIR, "dual_relationships_report.txt")
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
OUT_DOT = os.path.join(INPUT_DIR, "family_tree_highlighted.dot")

PALETTE = [
    ("#fff59d", "#d97706", "#eab308", "#92400e"),  # 1: Gold
    ("#f3e8ff", "#6b21a8", "#7e22ce", "#581c87"),  # 2: Purple
    ("#dcfce7", "#166534", "#15803d", "#14532d"),  # 3: Green
]

def norm_name(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s)).lower()
    return re.sub(r"\s+", " ", s).strip()

def extract_person_card(rec):
    name, sex, birt, deat, mode = rec["xref"].strip("@"), "", "", "", None
    got_name = False
    for l in rec["lines"]:
        if l.startswith("1 NAME ") and not got_name:
            name = l[7:].replace("/", "").strip()
            got_name = True
        elif l.startswith("1 SEX "):
            sex = l[6:].strip()
        elif l.startswith("1 BIRT"):
            mode = "BIRT"
        elif l.startswith("1 DEAT"):
            mode = "DEAT"
        elif l.startswith("1 "):
            mode = None
        elif l.startswith("2 DATE ") and mode in ("BIRT", "DEAT"):
            m = re.search(r"\b(1[6789]\d{2}|20\d{2})\b", l[7:])
            if m:
                if mode == "BIRT" and not birt:
                    birt = m.group(1)
                elif mode == "DEAT" and not deat:
                    deat = m.group(1)
    return {"name": name, "sex": sex, "birt": birt, "deat": deat}

def parse_steps(line):
    path_str = line.split(":", 1)[1].strip()
    parts = re.split(r"\s*--\[([^\]]+)\]-->\s*", path_str)
    return [(parts[i].strip(), parts[i + 1].strip(), parts[i + 2].strip()) for i in range(0, len(parts) - 2, 2)]

def orient_cycle_consistently(steps, anchors=("rhoda corde", "david scott chesler"), father_first="armand"):
    if not steps:
        return steps
    nodes = [s[0] for s in steps]
    for anchor in anchors:
        for i, nm in enumerate(nodes):
            if norm_name(nm) == anchor:
                rotated = steps[i:] + steps[:i]
                if len(rotated) > 1 and (father_first and father_first in norm_name(rotated[-1][0])) and rotated[-1][1] == "spouses":
                    rev = []
                    for u, rel, v in reversed(rotated):
                        flip = {"father-child": "child-father", "child-father": "father-child",
                                "mother-child": "child-mother", "child-mother": "mother-child"}.get(rel, rel)
                        rev.append((v, flip, u))
                    return rev
                return rotated
    return steps

def parse_report_loops(report_path, anchors=None, father_first=""):
    with open(report_path, "r", encoding="utf-8") as f:
        text = f.read()
    section, loops, cur = "close", [], None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("=== PEDIGREE COLLAPSE"):
            section = "pedigree"
        elif line.startswith("=== CLOSE DUAL"):
            section = "close"
        elif line.startswith("=== FLAGGED"):
            section = "flagged"
        elif m := re.match(r"^(?:(?:Pedigree|Flagged)\s+)?Loop\s+#(\d+)\s+\((\d+)\s+people[^)]*\):\s*(.+)$", line):
            if cur:
                loops.append(cur)
            cur = {"category": section, "num": int(m.group(1)), "count": int(m.group(2)),
                   "summary": m.group(3), "cycle_steps": [], "stem_steps": []}
        elif cur and line.startswith("Exact cycle path:"):
            cur["cycle_steps"] = orient_cycle_consistently(parse_steps(line), anchors or (), father_first)
        elif cur and line.startswith("Connection from "):
            cur["stem_steps"] = parse_steps(line)
    if cur:
        loops.append(cur)
    return loops

def build_gedcom_lookup(ged_path):
    indis, fams, name_to_xrefs, person_fams, person_famc = {}, {}, {}, {}, {}
    for rec in parse_gedcom(ged_path):
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            indis[xref] = extract_person_card(rec)
            for l in rec["lines"]:
                if l.startswith("1 NAME "):
                    nn = norm_name(l[7:].replace("/", " "))
                    if nn:
                        name_to_xrefs.setdefault(nn, set()).add(xref)
        elif rec["tag"] == "FAM":
            h = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 HUSB @")), None)
            w = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 WIFE @")), None)
            chils = [f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 CHIL @")]
            fams[xref] = (h, w, chils)
            for p in (h, w):
                if p:
                    person_fams.setdefault(p, set()).add(xref)
            for c in chils:
                person_famc.setdefault(c, set()).add(xref)
    return indis, fams, name_to_xrefs, person_fams, person_famc

def resolve_step_pair(u_nm, v_nm, name_to_xrefs, person_fams, person_famc):
    def find_fam(ux, vx):
        for rel, shared in (
            ("spouses", person_fams.get(ux, set()) & person_fams.get(vx, set())),
            ("siblings", person_famc.get(ux, set()) & person_famc.get(vx, set())),
            ("parent-child", person_fams.get(ux, set()) & person_famc.get(vx, set())),
            ("child-parent", person_famc.get(ux, set()) & person_fams.get(vx, set())),
        ):
            if shared:
                return sorted(shared)[0], rel
        return None, None

    u_cands = sorted(name_to_xrefs.get(norm_name(u_nm), ()))
    v_cands = sorted(name_to_xrefs.get(norm_name(v_nm), ()))
    for ux in u_cands:
        for vx in v_cands:
            if ux != vx:
                fx, rel_type = find_fam(ux, vx)
                if fx:
                    return ux, vx, fx, rel_type
    return (u_cands[0] if u_cands else None), (v_cands[0] if v_cands else None), None, None

def select_loops(all_loops, req_type, loops_arg):
    if not loops_arg.strip():
        return [lp for lp in all_loops if req_type == "all" or lp["category"] == req_type][:1]
    selected = []
    for token in loops_arg.split(","):
        token = token.strip().lower()
        if not token:
            continue
        if ":" in token:
            cat, num_s = token.split(":", 1)
            cat = "close" if cat in ("close", "true") else cat
            if num_s.isdigit():
                num = int(num_s)
                selected.extend(lp for lp in all_loops if lp["category"] == cat and lp["num"] == num)
        elif token.isdigit():
            num = int(token)
            selected.extend(lp for lp in all_loops if (req_type == "all" or lp["category"] == req_type) and lp["num"] == num)
    return selected[:3]

def main():
    parser = argparse.ArgumentParser(description="Render up to 3 loops (Gold, Purple, Green) with step numbers and relation labels.")
    parser.add_argument("--type", choices=["close", "true", "pedigree", "flagged", "all"], default="close")
    parser.add_argument("--loops", default="", help="Up to 3 loops, e.g. 'close:19,pedigree:5'")
    parser.add_argument("--main-person", default=DEFAULT_MAIN_PERSON, help="Focal person for stem and cycle orientation.")
    parser.add_argument("--out-dot", default=OUT_DOT, help="Output .dot file path.")
    parser.add_argument("--no-stem", dest="include_stem", action="store_false", help="Hide the connection path from main person.")
    parser.set_defaults(include_stem=True)
    args = parser.parse_args()

    req_type = "close" if args.type in ("close", "true") else args.type
    raw_recs = parse_gedcom(MERGED_GED)
    ctx = resolve_main_context(raw_recs, args.main_person)
    dyn_anchors = tuple(norm_name(x) for x in (ctx["mother_name"], ctx["main_name"]) if x)
    f_first = norm_name(ctx["father_name"]).split()[0] if ctx["father_name"] else ""
    selected = select_loops(parse_report_loops(REPORT_TXT, dyn_anchors, f_first), req_type, args.loops)
    if not selected:
        print("[Step 5] No matching loops found.")
        return

    indis, fams, name_to_xrefs, person_fams, person_famc = build_gedcom_lookup(MERGED_GED)
    loop_xref_style, stem_xrefs, resolved_steps, resolved_stem_steps = {}, set(), [], []
    color_names = ["GOLD", "PURPLE", "GREEN"]

    for idx, lp in enumerate(selected):
        fill, border, edge_col, font_col = PALETTE[idx]
        print(f"  - [{color_names[idx]}] [{lp['category'].upper()} #{lp['num']}] ({lp['count']} people): {lp['summary'][:85]}...")
        for step_idx, (u_nm, rel_lbl, v_nm) in enumerate(lp["cycle_steps"], 1):
            ux, vx, fx, rel_type = resolve_step_pair(u_nm, v_nm, name_to_xrefs, person_fams, person_famc)
            if ux:
                loop_xref_style.setdefault(ux, (fill, border))
            if vx:
                loop_xref_style.setdefault(vx, (fill, border))
            resolved_steps.append((idx, step_idx, ux, vx, fx, rel_type, rel_lbl))
        if args.include_stem:
            for u_nm, rel_lbl, v_nm in lp["stem_steps"]:
                ux, vx, fx, rel_type = resolve_step_pair(u_nm, v_nm, name_to_xrefs, person_fams, person_famc)
                stem_xrefs.update(x for x in (ux, vx) if x)
                if (ux, vx, fx) not in [(s[0], s[1], s[2]) for s in resolved_stem_steps]:
                    resolved_stem_steps.append((ux, vx, fx, rel_type, rel_lbl))

    active_indis = set(loop_xref_style) | stem_xrefs
    active_fams, all_nodes = [], set()
    for fx, (h, w, chils) in fams.items():
        members = [x for x in (h, w, *chils) if x in active_indis]
        if len(members) >= 2:
            active_fams.append((fx, h, w, chils))
            all_nodes.update(x for x in (h, w, *members) if x and x in indis)

    port_sets = [(":s", ":e", ":n"), (":s", ":w", ":n"), (":se", ":e", ":ne")]

    out_dot_path = args.out_dot
    with open(out_dot_path, "w", encoding="utf-8") as out:
        out.write('digraph FocusedLoops {\n  graph [rankdir=TB, splines=line, nodesep=0.75, ranksep=1.25, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.14,0.07"];\n')
        out.write('  edge [fontname="Segoe UI", fontsize=9, penwidth=2.4, arrowsize=0.8];\n\n')
        for ix in sorted(all_nodes):
            info = indis[ix]
            yr = f"\\n({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
            lbl = f"{info['name']}{yr}".replace('"', '\\"')
            if ix in loop_xref_style:
                fill, bord = loop_xref_style[ix]
                pw = "3.2"
            elif ix in stem_xrefs:
                fill, bord, pw = "#fef08a", "#ca8a04", "2.8"
            else:
                fill = "#ffe4ec" if info["sex"] == "F" else ("#dceeff" if info["sex"] == "M" else "#f2f2f2")
                bord, pw = "#888888", "1.4"
            out.write(f'  {ix.strip("@")} [label="{lbl}", fillcolor="{fill}", color="{bord}", penwidth={pw}];\n')

        out.write("\n")
        for fx, h, w, chils in active_fams:
            fid = fx.strip("@")
            out.write(f'  {fid} [shape=oval, style=filled, label="married", fontsize=8, margin="0.06,0.03", fillcolor="#fffbe6", color="#b59a3b", penwidth=2.0];\n')
            if h in all_nodes:
                out.write(f'  {h.strip("@")} -> {fid} [dir=none, color="#1d4ed8", penwidth=2.6, weight=10];\n')
            if w in all_nodes:
                out.write(f'  {w.strip("@")} -> {fid} [dir=none, color="#be185d", penwidth=2.6, weight=10];\n')
            for c in chils:
                if c in all_nodes:
                    out.write(f'  {fid} -> {c.strip("@")} [color="#1f2937", penwidth=2.4, weight=10];\n')

        out.write("\n")
        for s_idx, (ux, vx, fx, rel_type, rel_lbl) in enumerate(resolved_stem_steps):
            if ux in all_nodes and vx in all_nodes and fx:
                uid, vid = ux.strip("@"), vx.strip("@")
                if rel_type == "siblings":
                    out.write(f'  {uid}:n -> {vid}:n [id="sib_stem_{s_idx}", dir=forward, color="#d97706", fontcolor="#b45309", penwidth=3.0, style=dashed, constraint=false, xlabel=" {rel_lbl}"];\n')
                elif rel_type == "spouses":
                    out.write(f'  {uid}:s -> {vid}:s [id="sp_stem_{s_idx}", dir=forward, color="#d97706", fontcolor="#b45309", penwidth=3.0, style=dashed, constraint=false, xlabel=" {rel_lbl}"];\n')
                else:
                    out.write(f'  {uid} -> {vid} [dir=forward, color="#d97706", fontcolor="#b45309", penwidth=3.0, style=dashed, constraint=false, xlabel=" {rel_lbl}"];\n')

        out.write("\n")
        sp_ports = [":sw", ":s", ":se"]
        sib_ports = [":nw", ":n", ":ne"]
        pc_ports = [(":sw", ":nw"), (":s", ":n"), (":se", ":ne")]
        for idx, step_idx, ux, vx, fx, rel_type, rel_lbl in resolved_steps:
            _, _, edge_col, font_col = PALETTE[idx]
            sp_p, sib_p = sp_ports[idx % 3], sib_ports[idx % 3]
            p_bot, p_top = pc_ports[idx % 3]
            if ux in all_nodes and vx in all_nodes and fx:
                uid, vid = ux.strip("@"), vx.strip("@")
                if rel_type == "siblings":
                    out.write(f'  {uid}{sib_p} -> {vid}{sib_p} [id="sib_{idx}_{step_idx}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel=" #{step_idx}: {rel_lbl}"];\n')
                elif rel_type == "spouses":
                    out.write(f'  {uid}{sp_p} -> {vid}{sp_p} [id="sp_{idx}_{step_idx}", dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel=" #{step_idx}: {rel_lbl}"];\n')
                elif rel_type == "parent-child":
                    out.write(f'  {uid}{p_bot} -> {vid}{p_top} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel=" #{step_idx}: {rel_lbl}"];\n')
                else:
                    out.write(f'  {uid}{p_top} -> {vid}{p_bot} [dir=forward, color="{edge_col}", fontcolor="{font_col}", penwidth=3.0, style=bold, constraint=false, xlabel=" #{step_idx}: {rel_lbl}"];\n')
        out.write("}\n")

    print(f"[Step 5] DONE! Wrote {len(all_nodes)} people, {len(active_fams)} families to {out_dot_path}")

if __name__ == "__main__":
    main()

