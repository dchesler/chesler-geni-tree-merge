import os
import re
from collections import defaultdict, deque

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
AUDIT_REPORT = os.path.join(INPUT_DIR, "merge_audit_report.txt")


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


def get_indi_name(lines):
    for line in lines:
        if line.startswith("1 NAME "):
            return line[7:].replace("/", "").strip()
    return "(Unnamed)"


def get_indi_dates(lines):
    birt, deat = "", ""
    mode = None
    for line in lines:
        if line.startswith("1 BIRT"):
            mode = "BIRT"
        elif line.startswith("1 DEAT"):
            mode = "DEAT"
        elif line.startswith("1 "):
            mode = None
        elif line.startswith("2 DATE ") and mode == "BIRT" and not birt:
            birt = line[7:].strip()
        elif line.startswith("2 DATE ") and mode == "DEAT" and not deat:
            deat = line[7:].strip()
    return birt, deat


def parse_txt_charts(input_dir):
    expected_edges = []
    txt_files = sorted(
        f for f in os.listdir(input_dir)
        if f.lower().endswith(".txt") and f != os.path.basename(AUDIT_REPORT)
    )
    print(f"[Step 2] Found {len(txt_files)} .txt chart file(s) to cross-check.", flush=True)

    for fname in txt_files:
        print(f"  - Parsing chart: {fname}", flush=True)
        path = os.path.join(input_dir, fname)
        stack = {}
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for raw in f:
                line = raw.strip()
                m = re.match(r"^(\d+)\.\s+(.+)$", line)
                if m:
                    gen = int(m.group(1))
                    rest = m.group(2)
                    name = re.split(r"\s+(?:b\.|d\.)\s+", rest)[0].strip()
                    stack[gen] = name
                    if gen > 1 and (gen - 1) in stack:
                        expected_edges.append((fname, stack[gen - 1], name))
    return expected_edges


def main():
    if not os.path.exists(MERGED_GED):
        print(f"ERROR: {MERGED_GED} not found. Run step1_merge_geni.py first.", flush=True)
        return

    print(f"[Step 2] Loading {MERGED_GED}...", flush=True)
    records = parse_gedcom(MERGED_GED)

    adj = defaultdict(set)
    indis = {}
    fams = {}

    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            indis[xref] = {
                "name": get_indi_name(rec["lines"]),
                "dates": get_indi_dates(rec["lines"]),
            }
            adj[xref]
        elif rec["tag"] == "FAM":
            members = []
            has_parents = False
            for l in rec["lines"]:
                if l.startswith(("1 HUSB @", "1 WIFE @")):
                    has_parents = True
                    members.append(f"@{l.split('@')[1]}@")
                elif l.startswith("1 CHIL @"):
                    members.append(f"@{l.split('@')[1]}@")
            fams[xref] = {"members": members, "has_parents": has_parents}

    print(f"[Step 2] Building family graph ({len(indis)} people, {len(fams)} families)...", flush=True)
    for fx, fd in fams.items():
        members = [m for m in fd["members"] if m in indis]
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                adj[members[i]].add(members[j])
                adj[members[j]].add(members[i])

    print("[Step 2] Traversing graph for disconnected islands...", flush=True)
    visited = set()
    components = []
    for ind in indis:
        if ind not in visited:
            comp = []
            q = deque([ind])
            visited.add(ind)
            while q:
                curr = q.popleft()
                comp.append(curr)
                for nxt in adj[curr]:
                    if nxt not in visited:
                        visited.add(nxt)
                        q.append(nxt)
            components.append(comp)

    components.sort(key=len, reverse=True)
    print(f"[Step 2] Found {len(components)} connected tree island(s).", flush=True)

    txt_edges = parse_txt_charts(INPUT_DIR)
    all_indi_names = [v["name"].lower() for v in indis.values()]
    missing_from_ged = []
    for fname, parent, child in txt_edges:
        tokens = [t.lower() for t in re.findall(r"[A-Za-z]{3,}", child)]
        if tokens and not any(all(tok in n for tok in tokens[:2]) for n in all_indi_names):
            missing_from_ged.append((fname, parent, child))

    print(f"[Step 2] Writing audit report to {AUDIT_REPORT}...", flush=True)
    with open(AUDIT_REPORT, "w", encoding="utf-8") as rep:
        rep.write("=== GENI GEDCOM MERGE & GRAPH AUDIT ===\n\n")
        rep.write(f"Unique Individuals (INDI): {len(indis)}\n")
        rep.write(f"Unique Families (FAM):     {len(fams)}\n")
        rep.write(f"Connected Tree Islands:    {len(components)}\n\n")

        rep.write("=== CONNECTED COMPONENTS (ISLANDS) ===\n")
        for idx, comp in enumerate(components, 1):
            rep.write(f"\nIsland #{idx} ({len(comp)} people):\n")
            sample = comp if len(comp) <= 30 else comp[:15]
            for ix in sample:
                b, d = indis[ix]["dates"]
                dt_str = f" ({b} - {d})" if (b or d) else ""
                rep.write(f"  * {indis[ix]['name']}{dt_str} [{ix}]\n")
            if len(comp) > 30:
                rep.write(f"  ... plus {len(comp) - 15} more people in main tree.\n")

        parentless = [fx for fx, fd in fams.items() if not fd["has_parents"] and len(fd["members"]) > 1]
        rep.write(f"\n=== PARENTLESS SIBLING GROUPS ({len(parentless)}) ===\n")
        for fx in parentless:
            names = [f"{indis[m]['name']} [{m}]" for m in fams[fx]["members"] if m in indis]
            rep.write(f"  * {fx}: {', '.join(names)}\n")

        if txt_edges:
            rep.write(f"\n=== .TXT CHART CROSS-CHECK ===\n")
            rep.write(f"Checked {len(txt_edges)} parent-child links across .txt charts.\n")
            if missing_from_ged:
                rep.write("Potential missing individuals from .txt charts:\n")
                for fn, p, c in missing_from_ged:
                    rep.write(f"  * [{fn}] Parent: {p} -> Child: {c}\n")
            else:
                rep.write("All individuals from the .txt charts were accounted for in the merged GEDCOM.\n")

    print("[Step 2] DONE! Summary:", flush=True)
    for idx, comp in enumerate(components, 1):
        preview = ", ".join(indis[x]["name"] for x in comp[:3])
        print(f"  - Island #{idx}: {len(comp)} people (e.g., {preview})", flush=True)


if __name__ == "__main__":
    main()
