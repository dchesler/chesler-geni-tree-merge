import re
from collections import defaultdict

def _norm(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s)).lower().replace("/", " ")
    return re.sub(r"\s+", " ", s).strip()

def _indi_name(rec):
    return next((_norm(b[0][7:]) for b in rec["blocks"] if b[0].startswith("1 NAME ")), "")

def _indi_byear(rec):
    for b in rec["blocks"]:
        if b[0].startswith("1 BIRT"):
            for sub in b[1:]:
                if sub.startswith("2 DATE "):
                    m = re.search(r"\b(1[6789]\d{2}|20\d{2})\b", sub[7:])
                    if m:
                        return int(m.group(1))
    return None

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

def _merge_fam_pair(merged_records, keep_fx, drop_fx):
    if drop_fx not in merged_records or keep_fx == drop_fx:
        return False
    for b in merged_records[drop_fx]["blocks"]:
        if b[0].startswith(("1 HUSB @", "1 WIFE @")):
            continue
        if b not in merged_records[keep_fx]["blocks"]:
            merged_records[keep_fx]["blocks"].append(b)
    merged_records.pop(drop_fx, None)
    return True

def deduplicate_parallel_families(merged_records):
    """Merges duplicate spouses of the same person and duplicate FAM records."""
    def _famc_set(ix):
        if not ix or ix not in merged_records:
            return set()
        return {b[0].split()[2] for b in merged_records[ix]["blocks"] if b[0].startswith("1 FAMC @")}

    merged_count = 0

    # Pass 0: Merge two spouses of the SAME person if they have identical normalized names & non-conflicting birth/parents
    person_spouses = defaultdict(list)
    for fx, rec in merged_records.items():
        if rec["tag"] == "FAM":
            h = next((f"@{b[0].split('@')[1]}@" for b in rec["blocks"] if b[0].startswith("1 HUSB @")), None)
            w = next((f"@{b[0].split('@')[1]}@" for b in rec["blocks"] if b[0].startswith("1 WIFE @")), None)
            if h and w and h in merged_records and w in merged_records:
                person_spouses[h].append(w)
                person_spouses[w].append(h)

    for _, sp_list in person_spouses.items():
        by_nm = defaultdict(list)
        for sp in dict.fromkeys(sp_list):
            if sp in merged_records:
                nm = _indi_name(merged_records[sp])
                if nm and "unknown" not in nm:
                    by_nm[nm].append(sp)
        for group in by_nm.values():
            active = [x for x in group if x in merged_records]
            if len(active) >= 2:
                # Prefer Geni record (@I...@) over PDF record (@I_PDF_...@)
                active.sort(key=lambda x: 1 if x.startswith("@I_PDF_") else 0)
                keep_sp = active[0]
                kb = _indi_byear(merged_records[keep_sp])
                kf = _famc_set(keep_sp)
                for drop_sp in active[1:]:
                    if drop_sp not in merged_records:
                        continue
                    db = _indi_byear(merged_records[drop_sp])
                    df = _famc_set(drop_sp)
                    if kb and db and abs(kb - db) > 10:
                        continue
                    if kf and df and not (kf & df):
                        continue
                    merge_indi_into(merged_records, keep_sp, drop_sp)

    # Pass 0b: Merge two spouses of the SAME person if they share exact first name + exact birth year (e.g. Julius Kohn & Julius Corde)
    for _, sp_list in person_spouses.items():
        by_fn_yr = defaultdict(list)
        for sp in dict.fromkeys(sp_list):
            if sp in merged_records:
                nm = _indi_name(merged_records[sp])
                yr = _indi_byear(merged_records[sp])
                if nm and yr and "unknown" not in nm:
                    by_fn_yr[(nm.split()[0], yr)].append(sp)
        for group in by_fn_yr.values():
            active = [x for x in group if x in merged_records]
            if len(active) >= 2:
                active.sort(key=lambda x: 1 if x.startswith("@I_PDF_") else 0)
                keep_sp = active[0]
                kf = _famc_set(keep_sp)
                for drop_sp in active[1:]:
                    if drop_sp not in merged_records:
                        continue
                    df_set = _famc_set(drop_sp)
                    if kf and df_set and not (kf & df_set):
                        continue
                    merge_indi_into(merged_records, keep_sp, drop_sp)

    # Re-read FAMs after spouse merges
    fams = [x for x, r in merged_records.items() if r["tag"] == "FAM"]
    fam_info = {}
    for fx in fams:
        blks = merged_records[fx]["blocks"]
        h = next((f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 HUSB @")), None)
        w = next((f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 WIFE @")), None)
        c = tuple(sorted(f"@{b[0].split('@')[1]}@" for b in blks if b[0].startswith("1 CHIL @")))
        fam_info[fx] = (h, w, c)

    # Pass A: Same two spouses (unordered pair {h, w}) -> always one FAM record
    by_couple = defaultdict(list)
    for fx, (h, w, _) in fam_info.items():
        if h and w:
            by_couple[frozenset((h, w))].append(fx)
    for group in by_couple.values():
        active = [fx for fx in group if fx in merged_records]
        if len(active) >= 2:
            active.sort(key=lambda fx: 0 if any(
                b[0] == "1 SEX M" for b in merged_records.get(fam_info[fx][0], {}).get("blocks", [])
            ) else 1)
            keep_fx = active[0]
            for drop_fx in active[1:]:
                if _merge_fam_pair(merged_records, keep_fx, drop_fx):
                    merged_count += 1

    # Pass B: Same single parent + exact same children
    by_wife_chils = defaultdict(list)
    by_husb_chils = defaultdict(list)
    for fx, (h, w, c) in fam_info.items():
        if fx in merged_records:
            if w and c:
                by_wife_chils[(w, c)].append(fx)
            if h and c:
                by_husb_chils[(h, c)].append(fx)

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
                if _famc_set(kh) and _famc_set(dh) and not (_famc_set(kh) & _famc_set(dh)):
                    continue
                merge_indi_into(merged_records, kh, dh)
            if kw and dw and kw != dw:
                if _famc_set(kw) and _famc_set(dw) and not (_famc_set(kw) & _famc_set(dw)):
                    continue
                merge_indi_into(merged_records, kw, dw)
            if _merge_fam_pair(merged_records, keep_fx, drop_fx):
                merged_count += 1

    for rec in merged_records.values():
        if rec["tag"] == "INDI":
            rec["blocks"] = [
                b for b in rec["blocks"]
                if not (b[0].startswith(("1 FAMS @", "1 FAMC @")) and f"@{b[0].split('@')[1]}@" not in merged_records)
            ]
    return merged_count


