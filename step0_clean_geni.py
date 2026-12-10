import os
import re
from gedcom_io import parse_gedcom
from errata_loader import get_step0_strip_rules

INPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inputs")

def matches_drop_rule(rec, drop_token_sets):
    if rec["tag"] != "INDI" or not drop_token_sets:
        return False
    blob = " ".join([rec["header"]] + rec["lines"]).lower()
    norm = re.sub(r"[^a-z0-9]+", " ", blob)
    return any(all(tok in norm for tok in tok_set) for tok_set in drop_token_sets)

def clean_file(filepath, strip_spouses_of, drop_token_sets):
    records = parse_gedcom(filepath)
    drop_indis = {r["xref"] for r in records if r["xref"] and matches_drop_rule(r, drop_token_sets)}

    target_fams = set()
    target_spouses = set()
    for r in records:
        if r["tag"] == "FAM" and r["xref"]:
            husb = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 WIFE @")), None)
            if husb in strip_spouses_of and wife:
                target_fams.add(r["xref"])
                target_spouses.add(wife)
            elif wife in strip_spouses_of and husb:
                target_fams.add(r["xref"])
                target_spouses.add(husb)

    all_drop_indis = target_spouses | drop_indis
    drop_fams = set(target_fams)
    for r in records:
        if r["tag"] == "FAM" and r["xref"] and r["xref"] not in drop_fams:
            rem = [l for l in r["lines"] if l.startswith(("1 HUSB @", "1 WIFE @", "1 CHIL @")) and l.split(" ", 2)[2].strip() not in all_drop_indis]
            if not rem:
                drop_fams.add(r["xref"])

    strip_fams_tags = {f"1 FAMS {fx}" for fx in target_fams}
    out_lines = []
    for r in records:
        if r["xref"] in all_drop_indis or r["xref"] in drop_fams:
            continue
        out_lines.append(r["header"])
        for l in r["lines"]:
            if r["xref"] in strip_spouses_of and l in strip_fams_tags:
                continue
            if r["tag"] == "FAM" and l.startswith(("1 HUSB @", "1 WIFE @", "1 CHIL @")) and l.split(" ", 2)[2].strip() in all_drop_indis:
                continue
            out_lines.append(l)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(out_lines) + "\n")
    return len(target_fams), len(target_spouses), len(drop_indis)

def main():
    strip_spouses_of, drop_token_sets = get_step0_strip_rules()
    ged_files = sorted(f for f in os.listdir(INPUT_DIR) if f.lower().endswith(".ged"))
    print(f"[Step 0] Cleaning {len(ged_files)} GEDCOM file(s) using errata.ini rules...", flush=True)
    for fname in ged_files:
        fams_rm, sp_rm, drop_rm = clean_file(os.path.join(INPUT_DIR, fname), strip_spouses_of, drop_token_sets)
        if fams_rm or sp_rm or drop_rm:
            print(f"  - {fname}: removed {fams_rm} stripped marriage(s), {sp_rm} stripped spouse(s), {drop_rm} matched record(s)", flush=True)
    print("[Step 0] DONE!", flush=True)

if __name__ == "__main__":
    main()
