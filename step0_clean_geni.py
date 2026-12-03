import os
from gedcom_io import parse_gedcom

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
TARGET_XREF = "@I5630278256870021358@"
TARGET_RFN = "geni:5630278256870021358"

def is_mistake_rose(rec):
    if rec["tag"] != "INDI":
        return False
    for l in rec["lines"]:
        if l.startswith("1 NAME "):
            norm = l[7:].replace("/", " ").lower()
            if "mistake" in norm and "rose" in norm and "lefkowitz" in norm:
                return True
    return False

def clean_file(filepath):
    records = parse_gedcom(filepath)

    target_indis = {
        r["xref"] for r in records
        if r["tag"] == "INDI" and (
            r["xref"] == TARGET_XREF or f"1 RFN {TARGET_RFN}" in r["lines"]
        )
    }
    mistake_indis = {r["xref"] for r in records if is_mistake_rose(r) and r["xref"]}

    target_fams = set()
    target_cars = set()
    for r in records:
        if r["tag"] == "FAM":
            husbs = {l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")}
            if husbs & target_indis:
                target_fams.add(r["xref"])
                for l in r["lines"]:
                    if l.startswith("1 CHIL @"):
                        target_cars.add(l.split(" ", 2)[2].strip())

    drop_indis = target_cars | mistake_indis
    drop_fams = set(target_fams)

    # Also drop any FAM that becomes completely empty after removing Mistake-Rose Lefkowitz
    for r in records:
        if r["tag"] == "FAM" and r["xref"] not in drop_fams:
            rem_members = [
                l.split(" ", 2)[2].strip() for l in r["lines"]
                if l.startswith(("1 HUSB @", "1 WIFE @", "1 CHIL @"))
                and l.split(" ", 2)[2].strip() not in drop_indis
            ]
            if not rem_members:
                drop_fams.add(r["xref"])

    if not drop_indis and not drop_fams:
        return 0, 0, 0

    aharon_fams_tags = {f"1 FAMS {fx}" for fx in target_fams}
    drop_fams_tags = {f"1 FAMS {fx}" for fx in drop_fams} | {f"1 FAMC {fx}" for fx in drop_fams}
    drop_member_tags = (
        {f"1 HUSB {ix}" for ix in drop_indis}
        | {f"1 WIFE {ix}" for ix in drop_indis}
        | {f"1 CHIL {ix}" for ix in drop_indis}
    )

    out_lines = []
    for r in records:
        if r["xref"] in drop_fams or r["xref"] in drop_indis:
            continue
        out_lines.append(r["header"])
        for l in r["lines"]:
            if r["xref"] in target_indis and l in aharon_fams_tags:
                continue
            if r["tag"] == "INDI" and l in drop_fams_tags:
                continue
            if r["tag"] == "FAM" and l in drop_member_tags:
                continue
            out_lines.append(l)

    with open(filepath, "w", encoding="utf-8") as out:
        out.write("\n".join(out_lines) + "\n")

    return len(target_fams), len(target_cars), len(mistake_indis)

def main():
    ged_files = sorted(
        f for f in os.listdir(INPUT_DIR)
        if f.lower().endswith(".ged") and f != "merged_geni_master.ged"
    )
    print(f"[Step 0] Cleaning {len(ged_files)} source .ged file(s)...", flush=True)
    for fname in ged_files:
        fams_rm, cars_rm, rose_rm = clean_file(os.path.join(INPUT_DIR, fname))
        print(f"  - {fname}: removed {fams_rm} fake marriage(s), {cars_rm} car(s), {rose_rm} Mistake-Rose", flush=True)
    print("[Step 0] DONE!", flush=True)

if __name__ == "__main__":
    main()
