from collections import defaultdict

def merge_indi_into(merged_records, keep_ix, drop_ix):
    if keep_ix == drop_ix or keep_ix not in merged_records or drop_ix not in merged_records:
        return
    keep_rec, drop_rec = merged_records[keep_ix], merged_records[drop_ix]
    existing = set(keep_rec["blocks"])
    for b in drop_rec["blocks"]:
        if b not in existing and not b[0].startswith(("1 FAMC @", "1 FAMS @")):
            existing.add(b)
            keep_rec["blocks"].append(b)
    for rec in merged_records.values():
        if rec["tag"] == "FAM":
            new_blocks = []
            for b in rec["blocks"]:
                replaced = tuple(l.replace(drop_ix, keep_ix) for l in b)
                if replaced not in new_blocks:
                    new_blocks.append(replaced)
            rec["blocks"] = new_blocks
    merged_records.pop(drop_ix, None)

def deduplicate_parallel_families(merged_records):
    """Merges duplicate FAM records sharing the same spouse + children (e.g. duplicate father/mother profiles)."""
    fams = [x for x, r in merged_records.items() if r["tag"] == "FAM"]
    fam_info = {}
    for fx in fams:
        blks = merged_records[fx]["blocks"]
        h = next((f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 HUSB @")), None)
        w = next((f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 WIFE @")), None)
        c = tuple(sorted(f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 CHIL @")))
        fam_info[fx] = (h, w, c)

    by_wife_chils = defaultdict(list)
    by_husb_chils = defaultdict(list)
    for fx, (h, w, c) in fam_info.items():
        if w and c:
            by_wife_chils[(w, c)].append(fx)
        if h and c:
            by_husb_chils[(h, c)].append(fx)

    merged_count = 0
    for group in list(by_wife_chils.values()) + list(by_husb_chils.values()):
        active = [fx for fx in group if fx in merged_records]
        if len(active) < 2:
            continue
        keep_fx = active[0]
        kh, kw, _ = fam_info[keep_fx]
        for drop_fx in active[1:]:
            if drop_fx not in merged_records:
                continue
            dh, dw, _ = fam_info[drop_fx]
            if kh and dh and kh != dh:
                merge_indi_into(merged_records, kh, dh)
            if kw and dw and kw != dw:
                merge_indi_into(merged_records, kw, dw)
            for b in merged_records[drop_fx]["blocks"]:
                if b not in merged_records[keep_fx]["blocks"]:
                    merged_records[keep_fx]["blocks"].append(b)
            merged_records.pop(drop_fx, None)
            merged_count += 1

    # Strip any FAMS/FAMC pointers referencing deleted FAMs
    for rec in merged_records.values():
        if rec["tag"] == "INDI":
            rec["blocks"] = [
                b for b in rec["blocks"]
                if not (b[0].startswith(("1 FAMS @", "1 FAMC @")) and f"@{b[0].split('@')[1]}@" not in merged_records)
            ]
    return merged_count
