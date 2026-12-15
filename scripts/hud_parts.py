"""Colour-convert the supplied reference captures to the demo palette locally."""
from PIL import Image

# Source rectangles in hud-parts.tsx tile order. Key out the road, panel or radar.
PARTS = (
    (224, 192, 16, 16), (28, 88, 16, 16), (28, 104, 16, 16), (28, 120, 16, 16),
    (224, 62, 64, 2), (226, 65, 6, 6), (240, 56, 32, 5), (233, 93, 2, 2),
    (254, 184, 2, 2), (224, 62, 64, 10), (254, 178, 2, 2),
)


def generate(root, palette):
    source = root / "assets/arcade/screens"
    panel = Image.open(source / "round1-start.png").convert("RGB")
    cast = Image.open(source / "attract-title.png").convert("RGB")
    sheet = Image.new("RGBA", (64, 16 * len(PARTS)))
    for n, (x, y, w, h) in enumerate(PARTS):
        frame = cast if 1 <= n <= 3 else panel
        if n == 10:
            frame = Image.open(source / "round1-gameplay.png").convert("RGB")
        key = frame.getpixel((24, 88) if frame is cast else (224, 80) if n in (7, 8, 10) else (224, 72))
        for j in range(h):
            for i in range(w):
                rgb = frame.getpixel((x+i, y+j))
                if rgb != key:
                    color = min(palette[1:], key=lambda c: sum((a-b)**2 for a,b in zip(c,rgb)))
                    sheet.putpixel((i, 16*n+j), color + (255,))
    output = root / "build/hud-parts.png"
    output.parent.mkdir(exist_ok=True)
    sheet.save(output)
    return sheet


if __name__ == "__main__":
    from compile_scroll_demo import PALETTE, ROOT, gime_rgb
    generate(ROOT, [gime_rgb(v) for v in PALETTE])
