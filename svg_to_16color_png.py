import io
import os
import shutil
import subprocess
import sys
import tempfile
from PIL import Image

def svg_to_16color_png(svg_path, png_path, width_px=1800, colors=16):
    # Render SVG to high-res RGBA PNG via Edge/Chrome headless (built into Windows) or cairosvg
    browser = next(
        (p for p in [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ] if os.path.exists(p)),
        None,
    )

    tmp_png = tempfile.mktemp(suffix=".png")
    try:
        if browser:
            # Read SVG aspect ratio from viewBox to size headless viewport cleanly
            import re
            svg_txt = open(svg_path, encoding="utf-8").read()
            vb = re.search(r'viewBox="([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)"', svg_txt)
            if vb:
                _, _, vw, vh = map(float, vb.groups())
                height_px = max(600, int(round(width_px * (vh / max(vw, 1.0)))) + 40)
            else:
                height_px = 1200

            abs_svg = "file:///" + os.path.abspath(svg_path).replace("\\", "/")
            subprocess.run(
                [
                    browser,
                    "--headless",
                    "--disable-gpu",
                    f"--window-size={width_px},{height_px}",
                    f"--screenshot={tmp_png}",
                    abs_svg,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            im = Image.open(tmp_png).convert("RGB")
            # Auto-crop excess white margin around the diagram
            bg = Image.new("RGB", im.size, (255, 255, 255))
            diff = Image.eval(Image.blend(im, bg, 0.0), lambda x: x)
            from PIL import ImageChops
            bbox = ImageChops.difference(im, bg).getbbox()
            if bbox:
                pad = 16
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(im.width, bbox[2] + pad)
                y1 = min(im.height, bbox[3] + pad)
                im = im.crop((x0, y0, x1, y1))
        else:
            # Fallback to Graphviz dot -Tpng if Edge/Chrome is unavailable
            dot_path = os.path.splitext(svg_path)[0] + ".dot"
            subprocess.run(["dot", "-Tpng", f"-Gdpi=150", dot_path, "-o", tmp_png], check=True)
            im = Image.open(tmp_png).convert("RGB")

        # Quantize to 16-color indexed palette (no dithering so text edges stay razor sharp)
        pal_im = im.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        pal_im.save(png_path, format="PNG", optimize=True)
        kb = os.path.getsize(png_path) / 1024.0
        print(f"[PNG] Wrote {png_path} ({pal_im.width}x{pal_im.height}px, {colors}-color indexed, {kb:.1f} KB)")
    finally:
        if os.path.exists(tmp_png):
            os.remove(tmp_png)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python svg_to_16color_png.py <input.svg> [output.png] [width_px]")
    in_svg = sys.argv[1]
    out_png = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(in_svg)[0] + ".png"
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 1800
    svg_to_16color_png(in_svg, out_png, width_px=w)