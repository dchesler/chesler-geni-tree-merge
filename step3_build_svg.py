import os
import re
from collections import defaultdict
from gedcom_io import parse_gedcom
from tree_layout import extract_indi, compute_generations, order_rank_nodes
import argparse
from dot_writer import write_dot_file
from anchor_utils import resolve_main_context, DEFAULT_MAIN_PERSON

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MERGED_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
OUTPUT_DOT = os.path.join(INPUT_DIR, "family_network.dot")

def prune_dead_end_pdfs(indis, fams):
    """Iteratively strips leaf @I_PDF_ nodes that don't bridge or descend into core Geni GEDCOM relatives."""
    core = {ix for ix in indis if not ix.startswith("@I_PDF_")}
    adj = defaultdict(set)
    for _, husb, wife, chils, _ in fams:
        members = [x for x in (husb, wife, *chils) if x in indis]
        for u in members:
            for v in members:
                if u != v:
                    adj[u].add(v)

    keep = set(indis.keys())
    changed = True
    while changed:
        changed = False
        for n in list(keep):
            if n not in core:
                nbrs = [x for x in adj[n] if x in keep]
                if len(nbrs) <= 1:
                    keep.remove(n)
                    changed = True

    pruned_indis = {k: v for k, v in indis.items() if k in keep}
    pruned_fams = []
    for fx, h, w, chils, marr in fams:
        vh = h if h in pruned_indis else None
        vw = w if w in pruned_indis else None
        vc = [c for c in chils if c in pruned_indis]
        if vh or vw or vc:
            pruned_fams.append((fx, vh, vw, vc, marr))

    print(f"[Step 3] Pruned {len(indis) - len(pruned_indis)} dead-end PDF nodes -> {len(pruned_indis)} core people.", flush=True)
    return pruned_indis, pruned_fams

def main():
    if not os.path.exists(MERGED_GED):
        print(f"ERROR: {MERGED_GED} not found.", flush=True)
        return

    print(f"[Step 3] Reading {MERGED_GED}...", flush=True)
    records = parse_gedcom(MERGED_GED)

    indis, fams = {}, []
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
                    chils.append(f"@{l.split('@')[1]}@")
                elif l.startswith("1 MARR"):
                    mode = "MARR"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "MARR" and not marr:
                    ym = re.search(r"\b(\d{4})\b", l[7:])
                    marr = ym.group(1) if ym else ""
            fams.append((xref, husb, wife, chils, marr))

    indis, fams = prune_dead_end_pdfs(indis, fams)

    child_to_parent_fam = {}
    spouse_fam_count = defaultdict(int)
    spouses_of = defaultdict(list)

    for xref, husb, wife, chils, marr in fams:
        for c_xref in chils:
            child_to_parent_fam[c_xref] = xref.strip("@")
        if husb:
            spouse_fam_count[husb] += 1
        if wife:
            spouse_fam_count[wife] += 1
        if husb and wife:
            spouses_of[husb].append(wife)
            spouses_of[wife].append(husb)

    ap = argparse.ArgumentParser(); ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON); args, _ = ap.parse_known_args(); ctx = resolve_main_context(records, args.main_person); ANCHOR_XREF = ctx["gen0_anchor_xref"]; print(f"[Step 3] Computing generational tiers anchored on {ctx['gen0_anchor_name']} & {ctx['gen0_spouse_name'] or 'spouse'}...", flush=True)
    gen_map = compute_generations(indis, fams, ANCHOR_XREF)

    person_ranks = defaultdict(list)
    for ix, g in gen_map.items():
        person_ranks[g].append(ix.strip("@"))

    for g in sorted(person_ranks.keys()):
        person_ranks[g] = order_rank_nodes(person_ranks[g], fams, indis)
        cnt = len(person_ranks[g]); print(f"  - Gen {g:+d}: {cnt} {'person' if cnt == 1 else 'people'}", flush=True)

    fused_cnt, cluster_cnt = write_dot_file(
        OUTPUT_DOT, indis, fams, gen_map, person_ranks,
        child_to_parent_fam, spouse_fam_count, spouses_of
    )
    print(f"[Step 3] DONE! Wrote {OUTPUT_DOT} ({fused_cnt} fused couple cards, {cluster_cnt} multi-marriage clusters).", flush=True)
    print("Run: dot -Tsvg family_network.dot -o family_tree_generational.svg", flush=True)

if __name__ == "__main__":
    main()


