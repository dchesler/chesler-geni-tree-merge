import os
import re
from collections import defaultdict
from gedcom_io import parse_gedcom, group_level1_blocks, write_gedcom
from dedup_families import merge_indi_into, deduplicate_parallel_families

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MASTER_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")

def parse_indi_info(blocks):
    name_pairs = []
    byear = None
    in_birt = False
    for b in blocks:
        line0 = b[0]
        if line0.startswith("1 NAME "):
            in_birt = False
            raw = re.sub(r"\([^)]*\)", "", line0[7:]).replace("/", " ").lower()
            toks = [t for t in raw.split() if len(t) > 1 and t not in ("unknown", "ben", "bat")]
            if len(toks) >= 2:
                name_pairs.append((toks[0], toks[-1]))
            elif len(toks) == 1:
                name_pairs.append((toks[0], ""))
        elif line0.startswith("1 BIRT"):
            in_birt = True
            for sub in b[1:]:
                if sub.startswith("2 DATE ") and byear is None:
                    m = re.search(r"\b(1[789]\d{2}|200\d)\b", sub[7:])
                    if m:
                        byear = m.group(1)
        elif line0.startswith("1 "):
            in_birt = False
    return name_pairs, byear

def main():
    records = parse_gedcom(MASTER_GED)
    head = next((r for r in records if r["tag"] == "HEAD"), None)
    merged = {
        r["xref"]: {"tag": r["tag"], "header": r["header"], "blocks": group_level1_blocks(r["lines"])}
        for r in records
        if r["tag"] not in ("HEAD", "TRLR") and r["xref"] and not r["xref"].startswith(("@I_BRIDGE_", "@F_BRIDGE_"))
    }

    # Build spouse lookup so records without birth years can still match via (Name + SpouseName)
    spouses_map = defaultdict(set)
    for fx, rec in merged.items():
        if rec["tag"] == "FAM":
            h = next((f"@{b[0].split('@')[1]}@" for b in rec["blocks"] if b[0].startswith("1 HUSB @")), None)
            w = next((f"@{b[0].split('@')[1]}@" for b in rec["blocks"] if b[0].startswith("1 WIFE @")), None)
            if h and w:
                spouses_map[h].add(w)
                spouses_map[w].add(h)

    sig_to_ged = defaultdict(list)
    spouse_sig_to_ged = defaultdict(list)

    for ix, rec in merged.items():
        if rec["tag"] == "INDI" and not ix.startswith("@I_PDF_"):
            npairs, byear = parse_indi_info(rec["blocks"])
            if byear:
                for fn, sn in npairs:
                    sig_to_ged[(fn, sn, byear)].append(ix)
            for sp in spouses_map[ix]:
                if sp in merged:
                    sp_pairs, _ = parse_indi_info(merged[sp]["blocks"])
                    for fn, sn in npairs:
                        for sfn, _ in sp_pairs:
                            if fn and sfn:
                                spouse_sig_to_ged[(fn, sn, sfn)].append(ix)

    # Pass 1: Match by strict (FirstName, LastName, BirthYear)
    merged_cnt = 0
    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            npairs, byear = parse_indi_info(merged[ix]["blocks"])
            targets = set()
            if byear:
                for fn, sn in npairs:
                    targets.update(sig_to_ged.get((fn, sn, byear), []))
            if len(targets) == 1:
                merge_indi_into(merged, next(iter(targets)), ix)
                merged_cnt += 1

    # Pass 2: Match remaining PDF records missing birth year in GED via (FirstName, LastName, SpouseFirstName)
    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            npairs, _ = parse_indi_info(merged[ix]["blocks"])
            targets = set()
            for sp in spouses_map[ix]:
                if sp in merged:
                    sp_pairs, _ = parse_indi_info(merged[sp]["blocks"])
                    for fn, sn in npairs:
                        for sfn, _ in sp_pairs:
                            targets.update(spouse_sig_to_ged.get((fn, sn, sfn), []))
            if len(targets) == 1:
                merge_indi_into(merged, next(iter(targets)), ix)
                merged_cnt += 1

    print(f"[Step 1c] Merged {merged_cnt} PDF individual(s) into matching Geni GED records.", flush=True)

    dedup_fams = deduplicate_parallel_families(merged)
    print(f"[Step 1c] Merged {dedup_fams} parallel family record(s).", flush=True)

    write_gedcom(MASTER_GED, head, merged)
    print("[Step 1c] DONE!", flush=True)

if __name__ == "__main__":
    main()
