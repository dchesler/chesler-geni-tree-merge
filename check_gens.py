import re

with open("family_network.dot", encoding="utf-8") as f:
    txt = f.read()

q = chr(34)
labels = dict(re.findall(rf"^\s*(I\w+)\s+\[label={q}([^{q}]+){q}", txt, re.M))
ranks = [r.split() for r in re.findall(r"\{\s*rank=same;\s*([^\}]+)\}", txt) if r.strip().startswith("I")]
g0 = next(i for i, r in enumerate(ranks) if "I5630264564250081239" in r)

for offset in range(-g0, len(ranks) - g0):
    print(f"=== GEN {offset:+d} ({len(ranks[g0 + offset])} people) ===")
    if offset <= -6 or offset >= 3:
        for x in ranks[g0 + offset]:
            print("  *", labels[x].replace(r"\n", " "))
