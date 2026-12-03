import os
import re

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
OUTPUT_DOT = os.path.join(INPUT_DIR, "family_network.dot")


def parse_gedcom(filepath):
    records = []
    current = None
    with open(filepath, "r", encoding="utf-8-sig", errors="replace") as f:
        for raw_line in f:
            line = raw_line.rstrip("\r\n")
            if not line.strip():
                continue
            if line.startswith("0 "):
                if current:
                    records.append(current)
                parts = line.split(" ", 2)
                xref = parts[1] if len(parts) > 1 and parts[1].startswith("@") else None
                tag = parts[2] if xref and len(parts) > 2 else (parts[1] if len(parts) > 1 else "")
                current = {"xref": xref, "tag": tag, "lines": []}
            elif current is not None:
                current["lines"].append(line)
        if current:
            records.append(current)
    return records


def escape_label(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def extract_indi(rec):
    name = "(Unnamed)"
    sex = "U"
    birt = ""
    deat = ""
    mode = None

    for l in rec["lines"]:
        if l.startswith("1 NAME ") and name == "(Unnamed)":
            name = l[7:].replace("/", "").strip()
        elif l.startswith("1 SEX "):
            sex = l[6:].strip()
        elif l.startswith("1 BIRT"):
            mode = "BIRT"
        elif l.startswith("1 DEAT"):
            mode = "DEAT"
        elif l.startswith("1 "):
            mode = None
        elif l.startswith("2 DATE "):
            # Extract just the 4-digit year to keep 2,333 boxes compact
            ym = re.search(r"\b(\d{4})\b", l[7:])
            yr = ym.group(1) if ym else l[7:].strip()
            if mode == "BIRT" and not birt:
                birt = yr
            elif mode == "DEAT" and not deat:
                deat = yr

    dates = ""
    if birt or deat:
        dates = f"\n({birt}â€“{deat})"

    return name, sex, dates


def main():
    if not os.path.exists(MERGED_GED):
        print(f"ERROR: {MERGED_GED} not found.", flush=True)
        return

    print(f"[Step 3] Reading {MERGED_GED}...", flush=True)
    records = parse_gedcom(MERGED_GED)

    indis = {}
    fams = []

    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            indis[xref] = extract_indi(rec)
        elif rec["tag"] == "FAM":
            husb, wife, chils, marr = None, None, [], ""
            mode = None
            for l in rec["lines"]:
                if l.startswith("1 HUSB @"):
                    husb = f"@{l.split('@')[1]}@"
                elif l.startswith("1 WIFE @"):
                    wife = f"@{l.split('@')[1]}@"
                elif l.startswith("1 CHIL @"):
                    chils.append(f"@{l.split('@')[1]}@")
                elif l.startswith("1 MARR"):
                    mode = "MARR"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "MARR" and not marr:
                    ym = re.search(r"\b(\d{4})\b", l[7:])
                    marr = ym.group(1) if ym else ""
            fams.append((xref, husb, wife, chils, marr))

    print(f"[Step 3] Writing Graphviz DOT file for {len(indis)} people and {len(fams)} families...", flush=True)

    with open(OUTPUT_DOT, "w", encoding="utf-8") as out:
        out.write("digraph FamilyTree {\n")
        out.write('  graph [rankdir=TB, splines=ortho, nodesep=0.25, ranksep=0.75, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.12,0.06"];\n')
        out.write('  edge [color="#666666", arrowsize=0.6];\n\n')

        # Write individual nodes
        for xref, (name, sex, dates) in indis.items():
            node_id = xref.strip("@")
            if sex == "M":
                fill = "#dceeff"
                border = "#5b9bd5"
            elif sex == "F":
                fill = "#ffe4ec"
                border = "#d96b8a"
            else:
                fill = "#f2f2f2"
                border = "#999999"

            # Highlight David Scott Chesler & Diane Marie Barry for quick visual anchoring
            if node_id in ("I5630138687570101680", "I5630143348290063403"):
                fill = "#fff2b2"
                border = "#d48806"

            label = escape_label(f"{name}{dates}")
            out.write(f'  {node_id} [label="{label}", fillcolor="{fill}", color="{border}"];\n')

        out.write("\n")

        # Write family union nodes & edges
        for xref, husb, wife, chils, marr in fams:
            fam_id = xref.strip("@")
            marr_label = f"m.{marr}" if marr else ""
            out.write(
                f'  {fam_id} [shape=diamond, width=0.28, height=0.28, fixedsize=true, '
                f'label="{marr_label}", fontsize=7, fillcolor="#e8e8e8", color="#777777"];\n'
            )
            if husb and husb in indis:
                out.write(f'  {husb.strip("@")} -> {fam_id} [dir=none, color="#4a7ebb", penwidth=1.3];\n')
            if wife and wife in indis:
                out.write(f'  {wife.strip("@")} -> {fam_id} [dir=none, color="#c95b7b", penwidth=1.3];\n')
            for c in chils:
                if c in indis:
                    out.write(f'  {fam_id} -> {c.strip("@")};\n')

        out.write("}\n")

    print(f"[Step 3] DONE! Wrote {OUTPUT_DOT}", flush=True)
    print("\nNext, render the SVG with one of these commands:", flush=True)
    print("  1. Hierarchical top-down tree (best for generations):", flush=True)
    print('     dot -Tsvg family_network.dot -o family_tree_hierarchical.svg', flush=True)
    print("  2. Clustered galaxy/network layout (best for seeing clusters & in-law bridges):", flush=True)
    print('     sfdp -x -Goverlap=prism -Tsvg family_network.dot -o family_tree_cluster.svg', flush=True)


if __name__ == "__main__":
    main()

