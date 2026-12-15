"""Check the Tiled editor preview against the compiler and all part rectangles."""
import argparse
import subprocess
import xml.etree.ElementTree as ET

from PIL import Image
from compile_scroll_demo import (CROP, HUD_MAP, HUD_X, OUT, PALETTE, PARTS,
                                 ROUTE, gime_rgb, hud_parts, load_hud)


def render(tool, path, expected):
    target = OUT / (path.stem + ".png")
    subprocess.run([tool, "--no-smoothing", str(path), str(target)], check=True)
    with Image.open(target) as image:
        actual = image.convert("RGBA")
    if expected.size != actual.size or expected.tobytes() != actual.tobytes():
        raise ValueError(f"Tiled render differs from the compiled pixels in {target}")
    print(f"{path.name}: {actual.width} x {actual.height} matched")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rasterizer", default="tmxrasterizer")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    entries, anchors = load_hud()
    preview = Image.new("RGBA", (96, 224))

    def plot(x, y, ink):
        if ink:
            preview.putpixel((x, y), gime_rgb(PALETTE[ink]) + (255,))

    for y, col, ink in entries:
        plot(2*col, y, ink >> 4)
        plot(2*col+1, y, ink & 15)
    fx, fy = anchors["fuel"]
    for i in range(44):
        plot(2*(fx-HUD_X)+i, fy, 3)
    rx, ry = anchors["radar"]
    for i in reversed(range(6)):
        x, y, _ = ROUTE[i*88]
        for j in range(2):
            for k in range(2):
                plot(2*(rx-HUD_X+CROP[0]+(x+8)//24)+k, ry+2*(CROP[1]+(y+8)//24)+j, 11 if i else 1)
    render(args.rasterizer, HUD_MAP, preview)

    # Exercise every selectable part, including the ones outside the default layout.
    parts = ET.Element("map", orientation="orthogonal", width="8", height=str(2*len(PARTS)),
                       tilewidth="8", tileheight="8")
    ET.SubElement(parts, "tileset", firstgid="1", source="../../tiled/coco3/hud-parts.tsx")
    group = ET.SubElement(parts, "objectgroup", name="Parts")
    for i, (_, _, w, h) in enumerate(PARTS):
        ET.SubElement(group, "object", gid=str(i+1), id=str(i+1), x="0", y=str(i*16),
                      width=str(w), height=str(h))
    test = OUT / "hud-catalog.tmx"
    ET.ElementTree(parts).write(test, encoding="utf-8")
    render(args.rasterizer, test, hud_parts())


if __name__ == "__main__":
    main()
