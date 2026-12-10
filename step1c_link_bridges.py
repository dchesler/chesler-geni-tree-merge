import os
import re
from collections import defaultdict
from gedcom_io import parse_gedcom, group_level1_blocks, write_gedcom
from dedup_families import merge_indi_into, deduplicate_parallel_families
from errata_loader import get_clean_exclusions, get_pdf_to_geni_bridges

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MASTER_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")

def parse_indi_info(blocks):
    name_pairs = []
    byear = None
    is_private = False
    for b in blocks:
        line0 = b[0]
        if line0.startswith("1 NAME "):
            low_full = line0[7:].lower()
            if "private" in low_full or "unknown" in low_full or "?" in low_full:
                is_private = True
            raw = re.sub(r"\([^)]*\)", "", low_full).replace("/", " ")
            toks = [t for t in raw.split() if len(t) > 1 and t not in ("unknown", "private", "ben", "bat")]
            if len(toks) >= 2:
                name_pairs.append((toks[0], toks[-1]))
            elif len(toks) == 1:
                name_pairs.append((toks[0], ""))
        elif line0.startswith("1 BIRT"):
            for sub in b[1:]:
                if sub.startswith("2 DATE ") and byear is None:
                    m = re.search(r"\b(1[6789]\d{2}|20\d{2})\b", sub[7:])
                    if m:
                        byear = m.group(1)
    if is_private:
        return [], byear
    return name_pairs, byear

def birth_years_conflict(ged_byear, pdf_byear, max_diff=15):
    if ged_byear and pdf_byear:
        return abs(int(ged_byear) - int(pdf_byear)) > max_diff
    return False

def get_parent_name_pairs(merged, ix):
    pairs = set()
    for blk in merged[ix]["blocks"]:
        if blk[0].startswith("1 FAMC "):
            fx = blk[0].split()[2]
            if fx in merged:
                for fblk in merged[fx]["blocks"]:
                    if fblk[0].startswith(("1 HUSB ", "1 WIFE ")):
                        px = fblk[0].split()[2]
                        if px in merged:
                            npairs, _ = parse_indi_info(merged[px]["blocks"])
                            for fn, sn in npairs:
                                if fn and not fn.startswith(("unknown", "[unknown")):
                                    pairs.add((fn, sn))
    return pairs

def parents_conflict(merged, ged_ix, pdf_ix):
    """Returns True if both records have FAMC parents whose first names disagree."""
    ged_p = get_parent_name_pairs(merged, ged_ix)
    pdf_p = get_parent_name_pairs(merged, pdf_ix)
    if ged_p and pdf_p:
        ged_firsts = {fn for fn, _ in ged_p if fn}
        pdf_firsts = {fn for fn, _ in pdf_p if fn}
        if ged_firsts and pdf_firsts and not (ged_firsts & pdf_firsts):
            return True
    return False

def target_conflicts(merged, ged_ix, pdf_ix, pdf_byear, spouses_map):
    if ged_ix not in merged:
        return True
    _, ged_byear = parse_indi_info(merged[ged_ix]["blocks"])
    if birth_years_conflict(ged_byear, pdf_byear):
        return True
    if ged_byear:
        for sp in spouses_map.get(pdf_ix, ()):
            if sp in merged:
                _, sp_byear = parse_indi_info(merged[sp]["blocks"])
                if sp_byear and abs(int(ged_byear) - int(sp_byear)) > 45:
                    return True
    if ged_byear:
        gy = int(ged_byear)
        for frec in merged.values():
            if frec["tag"] == "FAM" and any(b[0] in (f"1 HUSB {pdf_ix}", f"1 WIFE {pdf_ix}") for b in frec["blocks"]):
                for b in frec["blocks"]:
                    if b[0].startswith("1 CHIL "):
                        cx = b[0].split()[2]
                        if cx in merged:
                            _, c_byear = parse_indi_info(merged[cx]["blocks"])
                            if c_byear and int(c_byear) < gy + 13:
                                return True
    return parents_conflict(merged, ged_ix, pdf_ix)

def merge_duplicate_unknown_spouses(merged):
    """Merges duplicate placeholder spouses married to the same person."""
    cnt = 0
    for ix in list(merged.keys()):
        rec = merged.get(ix)
        if not rec or rec["tag"] != "INDI":
            continue
        fams_as_husb, fams_as_wife = [], []
        for fx, frec in merged.items():
            if frec["tag"] != "FAM":
                continue
            h = next((f"@{b[0].split('@')[1]}@" for b in frec["blocks"] if b[0].startswith("1 HUSB @")), None)
            w = next((f"@{b[0].split('@')[1]}@" for b in frec["blocks"] if b[0].startswith("1 WIFE @")), None)
            if h == ix and w and w in merged:
                fams_as_husb.append((fx, w))
            elif w == ix and h and h in merged:
                fams_as_wife.append((fx, h))

        for fam_list in (fams_as_husb, fams_as_wife):
            unknown_spouses = [
                sp for _, sp in fam_list
                if sp in merged and "unknown" in next((b[0][7:].strip().lower() for b in merged[sp]["blocks"] if b[0].startswith("1 NAME ")), "")
            ]
            if len(unknown_spouses) >= 2:
                primary_sp = unknown_spouses[0]
                for dup_sp in unknown_spouses[1:]:
                    if dup_sp in merged and dup_sp != primary_sp:
                        merge_indi_into(merged, primary_sp, dup_sp)
                        cnt += 1
    return cnt
    
def main():
    records = parse_gedcom(MASTER_GED)
    head = next((r for r in records if r["tag"] == "HEAD"), None)
    merged = {
        r["xref"]: {"tag": r["tag"], "header": r["header"], "blocks": group_level1_blocks(r["lines"])}
        for r in records
        if r["tag"] not in ("HEAD", "TRLR") and r["xref"] and not r["xref"].startswith(("@I_BRIDGE_", "@F_BRIDGE_"))
    }

    # Purge records explicitly labeled "Mistake-" in Geni
    mistake_xrefs = {
        ix for ix, rec in merged.items()
        if rec["tag"] == "INDI" and any(
            b[0].startswith("1 NAME ") and any(b[0][7:].strip().lower().startswith(p.lower()) for p in get_clean_exclusions()[0])
            for b in rec["blocks"]
        )
    }
    for mx in mistake_xrefs:
        del merged[mx]
        for frec in merged.values():
            if frec["tag"] == "FAM":
                frec["blocks"] = [
                    b for b in frec["blocks"]
                    if not (b[0].startswith(("1 HUSB ", "1 WIFE ", "1 CHIL ")) and mx in b[0])
                ]
    if mistake_xrefs:
        print(f"[Step 1c] Removed {len(mistake_xrefs)} 'Mistake-' record(s).", flush=True)

    # Deduplicate identical @I_PDF_ records (same raw name + birth year + non-conflicting parents)
    pdf_sig_map = {}
    pdf_dedup_cnt = 0
    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            _, byear = parse_indi_info(merged[ix]["blocks"])
            full_raw = next((b[0][7:].strip().lower() for b in merged[ix]["blocks"] if b[0].startswith("1 NAME ")), "")
            sig = (full_raw, byear or "")
            if full_raw and sig in pdf_sig_map and pdf_sig_map[sig] in merged:
                cand = pdf_sig_map[sig]
                if not parents_conflict(merged, cand, ix):
                    merge_indi_into(merged, cand, ix)
                    pdf_dedup_cnt += 1
            elif full_raw:
                pdf_sig_map[sig] = ix
    if pdf_dedup_cnt:
        print(f"[Step 1c] Merged {pdf_dedup_cnt} duplicate PDF record(s).", flush=True)

    # Safeguard: Detach any @F_PDF_ FAMC whose parent names conflict with an existing Geni FAMC
    for ix, rec in merged.items():
        if rec["tag"] == "INDI" and not ix.startswith("@I_PDF_"):
            famc_blocks = [b for b in rec["blocks"] if b[0].startswith("1 FAMC ")]
            geni_famcs = [b[0].split()[2] for b in famc_blocks if not b[0].split()[2].startswith("@F_PDF_")]
            pdf_famcs = [b[0].split()[2] for b in famc_blocks if b[0].split()[2].startswith("@F_PDF_")]
            if geni_famcs and pdf_famcs:
                geni_parents = set()
                for fx in geni_famcs:
                    if fx in merged:
                        for fb in merged[fx]["blocks"]:
                            if fb[0].startswith(("1 HUSB ", "1 WIFE ")):
                                px = fb[0].split()[2]
                                if px in merged:
                                    geni_parents.update(parse_indi_info(merged[px]["blocks"])[0])
                for pfx in pdf_famcs:
                    if pfx in merged:
                        pdf_parents = set()
                        for fb in merged[pfx]["blocks"]:
                            if fb[0].startswith(("1 HUSB ", "1 WIFE ")):
                                px = fb[0].split()[2]
                                if px in merged:
                                    pdf_parents.update(parse_indi_info(merged[px]["blocks"])[0])
                        if geni_parents and pdf_parents and not (geni_parents & pdf_parents):
                            rec["blocks"] = [b for b in rec["blocks"] if b[0] != f"1 FAMC {pfx}"]
                            merged[pfx]["blocks"] = [b for b in merged[pfx]["blocks"] if b[0] != f"1 CHIL {ix}"]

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
            if not npairs:
                continue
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

    merged_cnt = 0

    # Pass 1: Exact (first_name, last_name, birth_year)
    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            npairs, byear = parse_indi_info(merged[ix]["blocks"])
            targets = set()
            if byear and npairs:
                for fn, sn in npairs:
                    targets.update(sig_to_ged.get((fn, sn, byear), []))
            targets = {t for t in targets if not target_conflicts(merged, t, ix, byear, spouses_map)}
            if len(targets) == 1:
                merge_indi_into(merged, next(iter(targets)), ix)
                merged_cnt += 1

    # Pass 2: Exact (first_name, last_name, spouse_first_name)
    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            npairs, byear = parse_indi_info(merged[ix]["blocks"])
            if not npairs:
                continue
            targets = set()
            for sp in spouses_map[ix]:
                if sp in merged:
                    sp_pairs, _ = parse_indi_info(merged[sp]["blocks"])
                    for fn, sn in npairs:
                        for sfn, _ in sp_pairs:
                            targets.update(spouse_sig_to_ged.get((fn, sn, sfn), []))
            targets = {t for t in targets if not target_conflicts(merged, t, ix, byear, spouses_map)}
            if len(targets) == 1:
                merge_indi_into(merged, next(iter(targets)), ix)
                merged_cnt += 1

    # Pass 3: Female maiden-to-married surname match sharing (first_name, spouse_first_name)
    fn_spfn_to_ged = defaultdict(list)
    for ix, rec in merged.items():
        if rec["tag"] == "INDI" and not ix.startswith("@I_PDF_"):
            npairs, _ = parse_indi_info(rec["blocks"])
            for fn, _ in npairs:
                if fn:
                    for sp in spouses_map[ix]:
                        if sp in merged:
                            sp_pairs, _ = parse_indi_info(merged[sp]["blocks"])
                            for sfn, _ in sp_pairs:
                                if sfn:
                                    fn_spfn_to_ged[(fn, sfn)].append(ix)

    for ix in list(merged.keys()):
        if ix.startswith("@I_PDF_") and ix in merged:
            sex_tag = next((b[0][6:].strip() for b in merged[ix]["blocks"] if b[0].startswith("1 SEX ")), "")
            if sex_tag == "M":
                continue
            npairs, byear = parse_indi_info(merged[ix]["blocks"])
            if not npairs:
                continue
            targets = set()
            for fn, _ in npairs:
                if fn:
                    for sp in spouses_map[ix]:
                        if sp in merged:
                            sp_pairs, _ = parse_indi_info(merged[sp]["blocks"])
                            for sfn, _ in sp_pairs:
                                if sfn:
                                    targets.update(fn_spfn_to_ged.get((fn, sfn), []))
            targets.discard(ix)
            targets = {t for t in targets if not target_conflicts(merged, t, ix, byear, spouses_map)}
            if len(targets) == 1:
                merge_indi_into(merged, next(iter(targets)), ix)
                merged_cnt += 1

    # Apply explicit [pdf_to_geni_bridges] from errata.ini
    for target_xref, name_pair in get_pdf_to_geni_bridges():
        if target_xref in merged:
            for ix in list(merged.keys()):
                if ix.startswith("@I_PDF_") and ix in merged:
                    npairs, _ = parse_indi_info(merged[ix]["blocks"])
                    if name_pair in npairs:
                        merge_indi_into(merged, target_xref, ix)
                        merged_cnt += 1
                        break

    unk_merged = merge_duplicate_unknown_spouses(merged)
    print(f"[Step 1c] Merged {merged_cnt} PDF individual(s) and {unk_merged} duplicate unknown spouse(s).", flush=True)

    dedup_fams = deduplicate_parallel_families(merged)
    print(f"[Step 1c] Merged {dedup_fams} parallel family record(s).", flush=True)

    write_gedcom(MASTER_GED, head, merged)
    print("[Step 1c] DONE!", flush=True)

if __name__ == "__main__":
    main()    





