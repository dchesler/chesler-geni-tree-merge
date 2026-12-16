import os
import re
import subprocess
import sys
import tempfile
from PIL import Image, ImageChops

def svg_to_16color_png(svg_path, png_path, width_px=3600, colors=12):
    browser = next(
        (p for p in [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ] if os.path.exists(p)),
        None,
    )

    tmp_png = tempfile.mktemp(suffix=".png")
    tmp_html = tempfile.mktemp(suffix=".html")
    try:
        if browser:
            svg_txt = open(svg_path, encoding="utf-8").read()
            vb = re.search(r'viewBox="([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)"', svg_txt)
            if vb:
                _, _, vw, vh = map(float, vb.groups())
                height_px = int(round(width_px * (vh / max(vw, 1.0)))) + 24
            else:
                height_px = 1400

            # Force explicit CSS width/height on the root <svg> so Edge scales the entire viewBox into width_px without cropping
            scaled_svg = re.sub(
                r'<svg\b[^>]*>',
                lambda m: re.sub(r'\s+(width|height)="[^"]*"', '', m.group(0))[:-1] + f' width="{width_px}px" height="{height_px - 24}px">',
                svg_txt,
                count=1,
            )
            html_wrap = f'<!DOCTYPE html><html><body style="margin:0;padding:0;background:#fff;overflow:hidden;text-rendering:geometricPrecision;-webkit-font-smoothing:none;">{scaled_svg}</body></html>'
            with open(tmp_html, "w", encoding="utf-8") as fh:
                fh.write(html_wrap)

            abs_html = "file:///" + os.path.abspath(tmp_html).replace("\\", "/")
            subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--force-device-scale-factor=1",
                    f"--window-size={width_px},{height_px}",
                    f"--screenshot={tmp_png}",
                    abs_html,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            im = Image.open(tmp_png).convert("RGB")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bbox = ImageChops.difference(im, bg).getbbox()
            if bbox:
                pad = 16
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(im.width, bbox[2] + pad)
                y1 = min(im.height, bbox[3] + pad)
                im = im.crop((x0, y0, x1, y1))
        else:
            dot_path = os.path.splitext(svg_path)[0] + ".dot"
            subprocess.run(["dot", "-Tpng", "-Gdpi=150", dot_path, "-o", tmp_png], check=True)
            im = Image.open(tmp_png).convert("RGB")

        pal_im = im.quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        pal_im.save(png_path, format="PNG", optimize=True)
        kb = os.path.getsize(png_path) / 1024.0
        print(f"[PNG] Wrote {png_path} ({pal_im.width}x{pal_im.height}px, {colors}-color indexed, {kb:.1f} KB)")
    finally:
        for p in (tmp_png, tmp_html):
            if os.path.exists(p):
                os.remove(p)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: py svg_to_16color_png.py <input.svg> [output.png] [width_px] [colors]")
    in_svg = sys.argv[1]
    out_png = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(in_svg)[0] + ".png"
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 2400
    c = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    svg_to_16color_png(in_svg, out_png, width_px=w, colors=c)