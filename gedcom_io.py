import os

def parse_gedcom(filepath):
    records, current = [], None
    with open(filepath, "r", encoding="utf-8-sig", errors="replace") as f:
        for raw_line in f:
            line = raw_line.rstrip("\r\n")
            if not line.strip():
                continue
            if line.startswith("0 "):
                if current:
                    records.append(current)
                parts = line.split(" ", 2)
                xref = parts[1] if len(parts) > 1 and parts[1].startswith("@") else None
                tag = parts[2] if xref and len(parts) > 2 else (parts[1] if len(parts) > 1 else "")
                current = {"xref": xref, "tag": tag, "header": line, "lines": []}
            elif current is not None:
                current["lines"].append(line)
        if current:
            records.append(current)
    return records

def group_level1_blocks(lines):
    blocks, cur = [], []
    for line in lines:
        if line.startswith("1 "):
            if cur:
                blocks.append(tuple(cur))
            cur = [line]
        else:
            cur.append(line)
    if cur:
        blocks.append(tuple(cur))
    return blocks

def extract_surname(blocks):
    for b in blocks:
        if b[0].startswith("1 NAME "):
            for sub in b[1:]:
                if sub.startswith("2 SURN ") and sub[7:].strip():
                    return sub[7:].strip()
            if "/" in b[0]:
                parts = b[0].split("/")
                if len(parts) >= 2 and parts[1].strip():
                    return parts[1].strip()
    return "Unknown"

def write_gedcom(output_path, head_record, merged_records):
    order = {"INDI": 1, "FAM": 2, "NOTE": 3, "SUBM": 4}
    sorted_xrefs = sorted(merged_records.keys(), key=lambda x: (order.get(merged_records[x]["tag"], 9), x))
    with open(output_path, "w", encoding="utf-8") as out:
        if head_record:
            out.write(head_record["header"] + "\n" + "\n".join(head_record["lines"]) + "\n")
        for xref in sorted_xrefs:
            rec = merged_records[xref]
            out.write(rec["header"] + "\n")
            for block in rec["blocks"]:
                out.write("\n".join(block) + "\n")
        out.write("0 TRLR\n")
