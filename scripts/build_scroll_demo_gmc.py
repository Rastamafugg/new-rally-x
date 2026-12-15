#!/usr/bin/env python3
"""Assemble the RAM program and place the bootstrap and streams in GMC ROM."""

import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/scroll-demo"
ROM = ROOT / "build/nrallyx-scroll-demo.rom"
BANK_BYTES = 0x4000
READABLE_BYTES = 0x3E00


def assemble(name, *defines):
    base = OUT / name
    subprocess.run(
        ["lwasm", "-9", "-fraw", f"-I{OUT}", f"--map={base}.map", f"-o{base}.bin",
         *[f"-D{define}" for define in defines], "src/scroll_demo/main.asm"],
        cwd=ROOT, check=True,
    )
    symbols = {name: int(value, 16) for name, value in re.findall(
        r"^Symbol: (\w+) .* = ([\da-fA-F]+)$", base.with_suffix(".map").read_text(), re.M)}
    return base.with_suffix(".bin").read_bytes(), symbols


def main():
    image = bytearray(b"\xff" * (4 * BANK_BYTES))
    segments = []

    def place(bank, offset, name, data):
        end = offset + len(data)
        if not (0 <= bank < 4 and 0 <= offset < end <= READABLE_BYTES):
            raise ValueError(f"{name}: outside the readable area of bank {bank}")
        if any(s["bank"] == bank and offset < s["end"] and end > s["offset"] for s in segments):
            raise ValueError(f"{name}: overlapping placement in bank {bank}")
        start = bank * BANK_BYTES + offset
        image[start:start + len(data)] = data
        segments.append(dict(name=name, bank=bank, offset=offset, end=end, size=len(data)))

    runtime, symbols = assemble("runtime")
    main_bytes = symbols["runtime_end"] - 0x2000
    overlay_bytes = symbols["overlay_end"] - 0xc000
    if not (0 < main_bytes <= 0x2000 and 0 < overlay_bytes <= 0x2000
            and len(runtime) == main_bytes + overlay_bytes):
        raise ValueError("runtime sections must each fit their fixed 8 KiB CPU page")
    static_hud_bytes = (OUT / "hud.bin").stat().st_size // 3
    if static_hud_bytes > symbols["dynamic_save"] - symbols["static_save"]:
        raise ValueError("HUD save-under overlaps the vehicle save area")
    place(0, 0x200, "runtime", runtime)
    ends = [0x200 + len(runtime), 0, 0, 0]
    table = [f"RUNTIME_BYTES equ {main_bytes}", f"OVERLAY_BYTES equ {overlay_bytes}", "stream_table"]
    for page in range(8):
        name = f"terrain_{page}"
        stream = (OUT / f"{name}.bin").read_bytes()
        bank = min(range(4), key=ends.__getitem__)
        offset = ends[bank]
        place(bank, offset, name, stream)
        ends[bank] += len(stream)
        table.append(f"        fcb {bank},${0x20 + page:02x}")
        table.append(f"        fdb ${0xc000 + offset:04x}")
    # Extra generated code pages use the same checked RLE bootstrap streams.
    from compile_scroll_demo import pack_page
    code_pages = []
    for group in range(4):
        data=bytearray(8192)
        for slot in range(4):
            variant=group*4+slot
            output=OUT/f"sprite_{variant}.bin"
            subprocess.run(["lwasm","-9","-fraw",f"-o{output}",str(OUT/f"sprite_{variant}.asm")],check=True)
            code=output.read_bytes()
            if len(code)>2048: raise ValueError(f"sprite {variant} exceeds its 2 KiB slot")
            data[slot*2048:slot*2048+len(code)]=code
        code_pages.append((0x28+group,bytes(data)))
    for page,name in ((0x2c,"hud_draw"),(0x2d,"hud_restore")):
        output=OUT/f"{name}.bin"
        subprocess.run(["lwasm","-9","-fraw",f"-Dhud_address={symbols['hud_address']}",f"-o{output}",str(OUT/f"{name}.asm")],check=True)
        code=output.read_bytes()
        if len(code)>8192: raise ValueError(f"{name} exceeds its 8 KiB page")
        code_pages.append((page,code.ljust(8192,b"\0")))
    for page,data in code_pages:
        stream=pack_page(data)
        bank=min((b for b in range(4) if ends[b]+len(stream)<=READABLE_BYTES),key=ends.__getitem__)
        offset=ends[bank]
        place(bank,offset,f"code_{page:02x}",stream)
        ends[bank]+=len(stream)
        table += [f"        fcb {bank},${page:02x}", f"        fdb ${0xc000+offset:04x}"]
    (OUT / "boot.inc").write_text("\n".join(table) + "\n")
    boot, _ = assemble("boot", "BOOT=1")
    place(0, 0, "bootstrap", boot)
    if image[:2] != b"DK":
        raise ValueError("missing CoCo cartridge autostart signature")
    ROM.write_bytes(image)
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "build.json").write_text(json.dumps({
        "rom_bytes": len(image), "sha256": digest, "segments": segments, "symbols": symbols,
    }, indent=2) + "\n")
    print(f"{ROM.relative_to(ROOT)}: {len(image)} bytes, SHA-256 {digest}")
    for bank in range(4):
        print(f"  GMC bank {bank}: {sum(s['size'] for s in segments if s['bank'] == bank)} bytes used")


if __name__ == "__main__":
    main()
