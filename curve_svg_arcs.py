import re
import sys

def curve_svg(svg_path):
    with open(svg_path, "r", encoding="utf-8") as f:
        svg = f.read()

    bent = 0
    def repl_edge(m):
        nonlocal bent
        block = m.group(0)
        id_m = re.search(r'\bid="(sib|sp)_([^"]+)"', block)
        if not id_m:
            return block
        kind, tag = id_m.group(1), id_m.group(2)
        path_m = re.search(r'<path([^>]*?)d="M\s*([-\d.]+),([-\d.]+)[^"]*?\s([-\d.]+),([-\d.]+)"([^>]*)/>', block)
        if not path_m:
            return block
        pre, x1s, y1s, x2s, y2s, post = path_m.groups()
        x1, y1, x2, y2 = float(x1s), float(y1s), float(x2s), float(y2s)
        span = abs(x2 - x1)
        layer = int(tag.split("_")[0]) if tag[0].isdigit() else 0
        lift = min(55.0, max(24.0, span * 0.11)) + layer * 10.0
        mx = (x1 + x2) / 2.0
        cy = (y1 - lift) if kind == "sib" else (y1 + lift)
        new_path = f'<path{pre}d="M {x1:.2f},{y1:.2f} Q {mx:.2f},{cy:.2f} {x2:.2f},{y2:.2f}"{post}/>'
        block = block.replace(path_m.group(0), new_path, 1)

        apex_y = 0.5 * y1 + 0.5 * cy + (-5.0 if kind == "sib" else 13.0)
        block = re.sub(
            r'(<text[^>]*?)\bx="[-\d.]+"\s+y="[-\d.]+"',
            rf'\1x="{mx:.2f}" y="{apex_y:.2f}"',
            block,
            count=1
        )
        bent += 1
        return block

    svg = re.sub(r'<g\b[^>]*\bid="(?:sib|sp)_[^"]+"[^>]*>.*?</g>', repl_edge, svg, flags=re.DOTALL)
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Bent {bent} sibling/spouse arcs in {svg_path}")

if __name__ == "__main__":
    for p in sys.argv[1:]:
        curve_svg(p)

