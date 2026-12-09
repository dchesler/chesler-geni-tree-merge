import os
import re
from gedcom_io import parse_gedcom, group_level1_blocks, write_gedcom
from pdf_parser import parse_descendant_pdf, build_event_lines

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MASTER_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")

def main():
    pdf_files = sorted(f for f in os.listdir(os.path.join(INPUT_DIR, "inputs")) if f.lower().endswith(".pdf"))
    if not pdf_files:
        print(f"No .pdf files found in {INPUT_DIR}.", flush=True)
        return

    print(f"[Step 1b] Loading master GEDCOM: {MASTER_GED}", flush=True)
    records = parse_gedcom(MASTER_GED)
    head_rec = next((r for r in records if r["tag"] == "HEAD"), None)
    merged, seen_blocks = {}, {}

    for rec in records:
        if rec["tag"] in ("HEAD", "TRLR") or not rec["xref"]:
            continue
        xref = rec["xref"]
        blocks = group_level1_blocks(rec["lines"])
        merged[xref] = {"tag": rec["tag"], "header": rec["header"], "blocks": blocks}
        seen_blocks[xref] = set(blocks)

    for idx, pdf_name in enumerate(pdf_files, 1):
        indis, fams, matched_uris, total_uris = parse_descendant_pdf(os.path.join(INPUT_DIR, "inputs", pdf_name), f"P{idx}")
        print(f"  ({idx}/{len(pdf_files)}) {pdf_name}: {len(indis)} people, {len(fams)} families ({matched_uris}/{total_uris} Geni IDs)", flush=True)

        for ix, lines in indis.items():
            if ix not in merged:
                merged[ix] = {"tag": "INDI", "header": f"0 {ix} INDI", "blocks": []}
                seen_blocks[ix] = set()
            for blk in group_level1_blocks(lines):
                if blk not in seen_blocks[ix]:
                    seen_blocks[ix].add(blk)
                    merged[ix]["blocks"].append(blk)

        for fx, husb, wife, chils, marr in fams:
            if not husb and not wife and not chils:
                continue
            existing_fx = None
            if husb in merged and wife in merged:
                for ex_fx, ex_rec in merged.items():
                    if ex_rec["tag"] == "FAM":
                        if any(b[0] == f"1 HUSB {husb}" for b in ex_rec["blocks"]) and any(b[0] == f"1 WIFE {wife}" for b in ex_rec["blocks"]):
                            existing_fx = ex_fx
                            break
            target_fx = existing_fx or fx
            if target_fx not in merged:
                merged[target_fx] = {"tag": "FAM", "header": f"0 {target_fx} FAM", "blocks": []}
                seen_blocks[target_fx] = set()

            fam_lines = []
            if husb:
                fam_lines.append(f"1 HUSB {husb}")
            if wife:
                fam_lines.append(f"1 WIFE {wife}")
            for c in chils:
                fam_lines.append(f"1 CHIL {c}")
            fam_lines.extend(build_event_lines("MARR", *marr))

            for blk in group_level1_blocks(fam_lines):
                if blk not in seen_blocks[target_fx]:
                    seen_blocks[target_fx].add(blk)
                    merged[target_fx]["blocks"].append(blk)

    # Repair all bidirectional FAMC/FAMS pointers
    for xref, rec in merged.items():
        if rec["tag"] == "FAM":
            for b in rec["blocks"]:
                l = b[0]
                if l.startswith(("1 HUSB @", "1 WIFE @")):
                    ix = f"@{l.split('@')[1]}@"
                    if ix in merged and (f"1 FAMS {xref}",) not in seen_blocks.setdefault(ix, set()):
                        seen_blocks[ix].add((f"1 FAMS {xref}",))
                        merged[ix]["blocks"].append((f"1 FAMS {xref}",))
                elif l.startswith("1 CHIL @"):
                    ix = f"@{l.split('@')[1]}@"
                    if ix in merged and (f"1 FAMC {xref}",) not in seen_blocks.setdefault(ix, set()):
                        seen_blocks[ix].add((f"1 FAMC {xref}",))
                        merged[ix]["blocks"].append((f"1 FAMC {xref}",))

    write_gedcom(MASTER_GED, head_rec, merged)
    indi_cnt = sum(1 for r in merged.values() if r["tag"] == "INDI")
    fam_cnt = sum(1 for r in merged.values() if r["tag"] == "FAM")
    print(f"[Step 1b] DONE! Updated master GEDCOM now has {indi_cnt} people and {fam_cnt} families.", flush=True)

if __name__ == "__main__":
    main()


