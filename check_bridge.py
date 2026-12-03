from gedcom_io import parse_gedcom

recs = parse_gedcom("merged_geni_master.ged")
keys = ("bella", "alexander /shefrin", "betsy", "samuel /adov", "samuel adov", "meyer/meer")

for r in recs:
    if r["tag"] == "INDI":
        txt = " ".join(r["lines"]).lower()
        if any(k in txt for k in keys):
            info = [l for l in r["lines"] if l.startswith(("1 NAME", "2 DATE", "1 FAM"))]
            print(r["xref"], info)
