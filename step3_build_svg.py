import os
import re
from collections import defaultdict
from gedcom_io import parse_gedcom
from tree_layout import extract_indi, compute_generations, order_rank_nodes
from dot_writer import ANCHOR_XREF, write_dot_file

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
OUTPUT_DOT = os.path.join(INPUT_DIR, "family_network.dot")

def main():
    if not os.path.exists(MERGED_GED):
        print(f"ERROR: {MERGED_GED} not found.", flush=True)
        return

    print(f"[Step 3] Reading {MERGED_GED}...", flush=True)
    records = parse_gedcom(MERGED_GED)

    indis, fams = {}, []
    child_to_parent_fam = {}
    spouse_fam_count = defaultdict(int)
    spouses_of = defaultdict(list)

    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            indis[xref] = extract_indi(rec)
        elif rec["tag"] == "FAM":
            husb, wife, chils, marr, mode = None, None, [], "", None
            for l in rec["lines"]:
                if l.startswith("1 HUSB @"):
                    husb = f"@{l.split('@')[1]}@"
                elif l.startswith("1 WIFE @"):
                    wife = f"@{l.split('@')[1]}@"
                elif l.startswith("1 CHIL @"):
                    c_xref = f"@{l.split('@')[1]}@"
                    chils.append(c_xref)
                    child_to_parent_fam[c_xref] = xref.strip("@")
                elif l.startswith("1 MARR"):
                    mode = "MARR"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "MARR" and not marr:
                    ym = re.search(r"\b(\d{4})\b", l[7:])
                    marr = ym.group(1) if ym else ""
            fams.append((xref, husb, wife, chils, marr))
            if husb:
                spouse_fam_count[husb] += 1
            if wife:
                spouse_fam_count[wife] += 1
            if husb and wife:
                spouses_of[husb].append(wife)
                spouses_of[wife].append(husb)

    print("[Step 3] Computing generational tiers anchored on Robert & Merilyn...", flush=True)
    gen_map = compute_generations(indis, fams, ANCHOR_XREF)

    person_ranks = defaultdict(list)
    for ix, g in gen_map.items():
        person_ranks[g].append(ix.strip("@"))

    for g in sorted(person_ranks.keys()):
        person_ranks[g] = order_rank_nodes(person_ranks[g], fams, indis)
        print(f"  - Gen {g:+d}: {len(person_ranks[g])} people", flush=True)

    fused_cnt, cluster_cnt = write_dot_file(
        OUTPUT_DOT, indis, fams, gen_map, person_ranks,
        child_to_parent_fam, spouse_fam_count, spouses_of
    )
    print(f"[Step 3] DONE! Wrote {OUTPUT_DOT} ({fused_cnt} fused couple cards, {cluster_cnt} multi-marriage clusters).", flush=True)
    print("Run: dot -Tsvg family_network.dot -o family_tree_generational.svg", flush=True)

if __name__ == "__main__":
    main()
