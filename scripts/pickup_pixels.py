"""Pixel-level checks for the Phase 2 flag pickup workload."""
import re


def verify_pixels(frames, out):
    import pickup_score
    from PIL import Image, ImageChops
    from compile_scroll_demo import (
        CROP, OUT, PALETTE, ROUTE, gime_rgb, load_hud, terrain, vehicle,
    )

    colors = [gime_rgb(c) for c in PALETTE]
    hud_entries, anchors = load_hud()
    layouts = [pickup_score.score_entries(hud_entries, state) for state in (False, True)]
    cars = {(body, direction): vehicle(body, direction)
            for body in (1, 2) for direction in range(4)}

    def world_image(packed):
        pixels = bytes(color for value in packed for color in (value >> 4, value & 15))
        image = Image.frombytes("P", (768, 1344), pixels)
        image.putpalette([channel for rgb in colors for channel in rgb])
        return image.convert("RGB")

    base_world = world_image((OUT / "terrain.bin").read_bytes())
    flag_world = world_image(terrain(True, objects={(17, 32): 1}))

    def paint_car(image, sprite, x, y):
        for dy, row in enumerate(sprite):
            py = y + dy
            if not 0 <= py < image.height:
                continue
            for dx, color in enumerate(row):
                px = x + dx
                if color is not None and 0 <= px < image.width:
                    image.putpixel((px, py), colors[color])

    def reference(frame):
        x, y = frame["vx"], frame["vy"]
        image = (base_world if frame["gone"] else flag_world).crop(
            (x, y, x + 320, y + 225))

        for row, col, byte in layouts[frame["gone"]]:
            image.putpixel((224 + 2 * col, row), colors[byte >> 4])
            image.putpixel((225 + 2 * col, row), colors[byte & 15])

        fuel_x, fuel_y = anchors["fuel"]
        for k in range(22):
            color = colors[3 if k + ((frame["tick"] >> 3) & 15) < 22 else 15]
            image.paste(color, (2 * fuel_x + 2 * k, fuel_y,
                                2 * fuel_x + 2 * k + 2, fuel_y + 1))

        radar_x, radar_y = anchors["radar"]

        def dot(cell_x, cell_y, color):
            px, py = 2 * (radar_x + cell_x), radar_y + 2 * cell_y
            image.paste(colors[color], (px, py, px + 2, py + 2))

        if not frame["gone"]:
            dot(17, 32, 3)

        rival_x, rival_y, rival_direction = ROUTE[
            (frame["distance"] + 88) % len(ROUTE)]
        world_rival_x = rival_x + 24 * CROP[0]
        world_rival_y = rival_y + 24 * CROP[1]
        dot((world_rival_x + 8) // 24, (world_rival_y + 8) // 24, 11)

        direction = frame["direction"]
        dot((frame["x"] + 8 - (direction == 2)) // 24,
            (frame["y"] + 8 - (direction == 3)) // 24,
            0 if frame["field"] & 8 else 1)

        rival = frame["car1"]
        if rival >> 8 != 255:
            paint_car(image, cars[2, rival_direction], rival & 255, rival >> 8)
        paint_car(image, cars[1, direction], frame["screen_x"], frame["y"] - y)
        return image.resize((640, 225), 0)

    for frame in frames:
        gone = int(frame["gone"])
        assert gone in (0, 1)
        assert frame["score"] == 100 * gone

    matched, split = [], []
    stamps = re.findall(r"STAMP (\d+) (\d+)", (out / "maze.log").read_text())
    for number, tick in stamps:
        with Image.open(out / f"sample_{int(number):04d}.png") as raw:
            screen = raw.convert("RGB").crop((0, 8, 640, 233))
        previous = None
        boundary = False
        # n counts fields from boot. Never match a similar image from
        # another 256-tick epoch on the return journey.
        center = int(number) // 2
        for index in range(max(0,center-16),min(len(frames),center+3)):
            frame = frames[index]
            if (int(tick) - frame["tick"]) % 256 > 2:
                continue
            bounds = ImageChops.difference(reference(frame), screen).getbbox()
            if not bounds:
                matched.append(index)
                break
            if previous and previous[0] == index - 1:
                old = previous[1]
                boundary |= old[3] <= bounds[1] or bounds[3] <= old[1]
            previous = index, bounds
        else:
            assert boundary, (number, tick, previous)
            split.append(int(number))

    owners = {str(owner): {"before": 0, "after": 0} for owner in (0, 1)}
    for index in matched:
        frame = frames[index]
        owners[str(frame["surface"] & 1)]["after" if frame["gone"] else "before"] += 1
    assert all(count for states in owners.values() for count in states.values()), owners

    assert {frames[i]["surface"] & 1 for i in matched if i >= len(frames)-8} == {0,1}
    return dict(exact=len(matched), split=len(split), owners=owners)
