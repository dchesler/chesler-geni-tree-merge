import os
from collections import defaultdict
from gedcom_io import parse_gedcom, group_level1_blocks, extract_surname, write_gedcom
from dedup_families import deduplicate_parallel_families

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
OUTPUT_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")

def main():
    ged_files = sorted(
        f for f in os.listdir(os.path.join(INPUT_DIR, "inputs"))
        if f.lower().endswith(".ged") and f != os.path.basename(OUTPUT_GED)
    )
    if not ged_files:
        print("ERROR: No input .ged files found.", flush=True)
        return

    head_record, merged_records, seen_blocks = None, {}, defaultdict(set)
    for idx, fname in enumerate(ged_files, 1):
        recs = parse_gedcom(os.path.join(INPUT_DIR, "inputs", fname))
        print(f"  ({idx}/{len(ged_files)}) {fname}: {len(recs)} records", flush=True)
        for rec in recs:
            if rec["tag"] == "HEAD":
                head_record = head_record or rec
            elif rec["tag"] != "TRLR" and rec["xref"]:
                xref = rec["xref"]
                merged_records.setdefault(xref, {"tag": rec["tag"], "header": rec["header"], "blocks": []})
                for block in group_level1_blocks(rec["lines"]):
                    if block[0].startswith("1 CHAN"):
                        merged_records[xref]["blocks"] = [
                            b for b in merged_records[xref]["blocks"] if not b[0].startswith("1 CHAN")
                        ] + [block]
                    elif block not in seen_blocks[xref]:
                        seen_blocks[xref].add(block)
                        merged_records[xref]["blocks"].append(block)

    dedup_cnt = deduplicate_parallel_families(merged_records)
    print(f"  - Merged {dedup_cnt} duplicate parallel family record(s)", flush=True)

    # Repair bidirectional FAMC/FAMS links
    for xref, rec in merged_records.items():
        if rec["tag"] == "FAM":
            for block in rec["blocks"]:
                line = block[0]
                if line.startswith(("1 HUSB @", "1 WIFE @")):
                    ix = f"@{line.split('@')[1]}@"
                    if ix in merged_records and (f"1 FAMS {xref}",) not in seen_blocks[ix]:
                        seen_blocks[ix].add((f"1 FAMS {xref}",))
                        merged_records[ix]["blocks"].append((f"1 FAMS {xref}",))
                elif line.startswith("1 CHIL @"):
                    ix = f"@{line.split('@')[1]}@"
                    if ix in merged_records and (f"1 FAMC {xref}",) not in seen_blocks[ix]:
                        seen_blocks[ix].add((f"1 FAMC {xref}",))
                        merged_records[ix]["blocks"].append((f"1 FAMC {xref}",))

    # Attach placeholder parent to parentless sibling groups for Topola
    added = 0
    for xref in list(merged_records.keys()):
        rec = merged_records[xref]
        if rec["tag"] == "FAM" and not any(b[0].startswith(("1 HUSB @", "1 WIFE @")) for b in rec["blocks"]):
            chils = [f"@{b[0].split('@')[1]}@" for b in rec["blocks"] if b[0].startswith("1 CHIL @")]
            if len(chils) > 1:
                surn = next(
                    (extract_surname(merged_records[c]["blocks"]) for c in chils
                     if c in merged_records and extract_surname(merged_records[c]["blocks"]) != "Unknown"),
                    "Unknown"
                )
                ph_xref = f"@I_PLACEHOLDER_{xref.strip('@')}@"
                merged_records[ph_xref] = {
                    "tag": "INDI",
                    "header": f"0 {ph_xref} INDI",
                    "blocks": [(f"1 NAME [Unknown Parent] /{surn}/", f"2 SURN {surn}"), (f"1 FAMS {xref}",)],
                }
                rec["blocks"].insert(0, (f"1 HUSB {ph_xref}",))
                added += 1

    write_gedcom(OUTPUT_GED, head_record, merged_records)
    print(f"[Step 1] DONE! Added {added} placeholder parent(s). Saved {OUTPUT_GED}", flush=True)

if __name__ == "__main__":
    main()


