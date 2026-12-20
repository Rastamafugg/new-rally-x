#!/usr/bin/env python3
"""Assemble the RAM program and place the bootstrap and streams in GMC ROM."""

import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
from compile_scroll_demo import FULL, OUT, CAPACITY, PICKUP, ROUND, PHASE4, pack_page, sprite_layout
from build_loading_screen import BAR_SLOTS, build_loading_screen
ROM = OUT.parent / ("nrallyx-" + OUT.name + ".rom")
BANK_BYTES = 0x4000
READABLE_BYTES = 0x3E00


def assemble(name, *defines):
    if PHASE4:
        defines += ("PHASE4=1",)
    if ROUND:
        defines += ("ROUND1=1",)
    if PICKUP:
        defines += ("PICKUP=1",)
    if CAPACITY or PICKUP:
        defines += ("LIVE_RADAR=1",)
    if CAPACITY:
        defines += ("CAPACITY=1",)
    if FULL:
        defines += ("MAZE=1",)
    base = OUT / name
    subprocess.run(
        ["lwasm", "-9", "-fraw", f"-I{OUT}", f"--map={base}.map", f"-o{base}.bin",
         *[f"-D{define}" for define in defines], "src/scroll_demo/main.asm"],
        cwd=ROOT, check=True,
    )
    symbols = {name: int(value, 16) for name, value in re.findall(
        r"^Symbol: (\w+) .* = ([\da-fA-F]+)$", base.with_suffix(".map").read_text(), re.M)}
    return base.with_suffix(".bin").read_bytes(), symbols


def sprite_pages():
    if PHASE4:
        pages=[]; labels=[]
        for page in (62,63):
            base=OUT/f'sprite_page_{page}'
            subprocess.run(['lwasm','-9','-fraw',f'--map={base}.map',f'-o{base}.bin',str(base.with_suffix('.asm'))],check=True)
            code=base.with_suffix('.bin').read_bytes()
            if len(code)>(4096 if page>=62 else 8192): raise ValueError(f'Sprite page {page} needs {len(code)} bytes')
            pages.append((page,code.ljust(8192,b'\0')))
            labels.extend(f'{name} equ ${value}' for name,value in re.findall(r'^Symbol: (p4_(?:draw|undo)_\d+) .* = ([\da-fA-F]+)$',base.with_suffix('.map').read_text(),re.M))
        labels += [f'p4_draw_{v} equ $c000\np4_bank_{v} equ 0' for v in range(48)]
        (OUT/'sprite_labels.inc').write_text('\n'.join(labels)+'\n')
        return pages
    pages = {}
    erasers = {}
    for variant in range(48 if PHASE4 else 16):
        if FULL:
            page, draw, undo = sprite_layout(variant)
            slots = (("sprite", draw, 768), ("undo", undo, 512))
        else:
            page = 40 + variant//4
            slots = (("sprite", 2048*(variant%4), 2048),)
        data = pages.setdefault(page, bytearray(8192))
        for prefix, offset, limit in slots:
            path = OUT / f"{prefix}_{variant}"
            output = path.with_suffix(".bin")
            subprocess.run(["lwasm","-9","-fraw",f"-o{output}",str(path.with_suffix(".asm"))],check=True)
            code = output.read_bytes()
            if not 0 < len(code) <= limit or offset + limit > len(data):
                raise ValueError(f"{path.name} exceeds its {limit}-byte slot")
            if prefix == "undo" and erasers.setdefault((page,offset),code) != code:
                raise ValueError(f"Car masks differ for variant {variant}")
            data[offset:offset+len(code)] = code
    return [(page, bytes(data)) for page,data in pages.items()]


def main():
    build_loading_screen(OUT)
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

    if FULL:
        subprocess.run(["lwasm", "-9", "-fraw", f"--map={OUT/'paint.map'}",
                        f"-o{OUT/'paint.bin'}", str(OUT/'paint.asm')], check=True)
        painters = re.findall(r"^Symbol: ((?:paint|dual)_\d+|p4_clip_span|p4_clip_column) .* = ([\da-fA-F]+)$",
                              (OUT/'paint.map').read_text(), re.M)
        (OUT/'painters.inc').write_text(''.join(f'{name} equ ${addr}\n' for name,addr in painters))
    phase4_pages = sprite_pages() if PHASE4 else None
    if PHASE4:
        (OUT/'light_patch.inc').write_text('LIGHT_PATCH_BANK equ 0\nLIGHT_PATCH_PTR equ $c000\nPATTERN_BANK equ 0\nPATTERN_PTR equ $c000\n')
    runtime, symbols = assemble("runtime")
    main_bytes = symbols["runtime_end"] - 0x2000
    overlay_bytes = symbols["overlay_end"] - 0xc000
    if ROUND:
        game = runtime[main_bytes+overlay_bytes:]
        runtime = runtime[:main_bytes+overlay_bytes]
        if not 0 < len(game) <= 8192:
            raise ValueError(f'Gameplay needs {len(game)} bytes')
    if not (0 < main_bytes <= 0x2000 and 0 < overlay_bytes <= 0x2000
            and len(runtime) == main_bytes + overlay_bytes):
        raise ValueError("runtime sections must each fit their fixed 8 KiB CPU page")
    static_hud_bytes = (OUT / "hud.bin").stat().st_size // 3
    if static_hud_bytes > symbols["dynamic_save"] - symbols["static_save"]:
        raise ValueError("HUD save-under overlaps the vehicle save area")
    place(0, symbols['RUNTIME_ROM'], "runtime", runtime)
    ends = [symbols['RUNTIME_ROM'] + len(runtime), 0, 0, 0]
    loading_page = symbols["LOADING_PAGE"]
    loading_table = ["loading_table"]
    for idx in range(3):
        ls_stream = (OUT / f"loading_{idx}.bin").read_bytes()
        ls_offset = ends[0]
        place(0, ls_offset, f"loading_{idx}", ls_stream)
        ends[0] += len(ls_stream)
        loading_table.append(f"        fcb ${loading_page + idx:02x}")
        loading_table.append(f"        fdb ${0xc000 + ls_offset:04x}")
    loading_table.append("loading_table_end")
    (OUT / "loading_boot.inc").write_text("\n".join(loading_table) + "\n")
    table = [f"RUNTIME_BYTES equ {main_bytes}", f"OVERLAY_BYTES equ {overlay_bytes}", "stream_table"]
    if FULL:
        paint = (OUT/"paint.bin").read_bytes()
        if len(paint) > 0x1900:
            raise ValueError("Tile paint routines overlap the road graph")
        data = paint.ljust(0x1900, b"\0") + (OUT/"roads.bin").read_bytes().ljust(1792, b"\0")
        (OUT/"terrain_3.bin").write_bytes(pack_page(data))
    streams = []
    pending = []
    if PHASE4:
        pending.append(('tile_patterns', (OUT/'tile_patterns.bin').read_bytes(), None))
        for variant in range(48):
            base=OUT/f'sprite_{variant}'
            subprocess.run(['lwasm','-9','-fraw',f'-o{base}.bin',str(base.with_suffix('.asm'))],check=True)
            pending.append((f'rom_sprite_{variant}',base.with_suffix('.bin').read_bytes(),None))
    for page in range(4 if FULL else 8):
        name = f"terrain_{page}"
        stream = (OUT / f"{name}.bin").read_bytes()
        if PHASE4:
            pending.append((name, stream, 0x30 + page))
            continue
        bank = min(range(4), key=ends.__getitem__)
        offset = ends[bank]
        place(bank, offset, name, stream)
        ends[bank] += len(stream)
        streams.append((bank, (0x30 if FULL else 0x20) + page, offset))
    # Extra generated code pages use the same checked RLE bootstrap streams.
    code_pages = phase4_pages if PHASE4 else sprite_pages()
    hud_pages = [(58,"hud_pair")] if FULL else [(44,"hud_draw"),(45,"hud_restore")]
    if PICKUP:
        hud_pages.append((symbols["PICKUP_HUD_PAGE"], "hud_collected"))
    if ROUND:
        hud_pages.append((55,"round_text"))
        code_pages.append((54,game.ljust(8192,b"\0")))
    for page,name in hud_pages:
        output=OUT/f"{name}.bin"
        defines = [f"-Dhud_page={symbols['hud_page']}"] if FULL else []
        if ROUND:
            defines.append(f"-Dmap_row={symbols['map_row']}")
        if PHASE4:
            defines += [f"-Dget_new={symbols['get_new']}",f"-Dp4_light_template={symbols['p4_light_template']}",
                        f"-Dp4_light_template_end={symbols['p4_light_template_end']}"]
            defines += [f'-D{name}={symbols[name]}' for name in ('p4_hud_restore_aux','p4_hud_fill_aux','p4_hud_cold_aux')]
        subprocess.run(["lwasm","-9","-fraw",*defines,f"-Dhud_address={symbols['hud_address']}",f"-o{output}",str(OUT/f"{name}.asm")],check=True)
        code=output.read_bytes()
        if len(code)>8192: raise ValueError(f"{name} exceeds its 8 KiB page")
        code_pages.append((page,code.ljust(8192,b"\0")))
    if PHASE4:
        delta=bytearray()
        for name,target in (('hud',60),('round_text',61)):
            dark_name='hud_pair' if name=='hud' else name
            light_name='hud_light' if name=='hud' else 'round_text_light'
            output=OUT/f'{light_name}.bin'
            subprocess.run(['lwasm','-9','-fraw',f'-Dhud_page={symbols["hud_page"]}',
                *[f'-D{name}={symbols[name]}' for name in ('p4_hud_restore_aux','p4_hud_fill_aux','p4_hud_cold_aux')],f'-Dmap_row={symbols["map_row"]}',f'-Dget_new={symbols["get_new"]}',f'-Dp4_light_template={symbols["p4_light_template"]}',f'-Dp4_light_template_end={symbols["p4_light_template_end"]}',f'-Dhud_address={symbols["hud_address"]}',
                f'-o{output}',str(OUT/f'{light_name}.asm')],check=True)
            dark=(OUT/f'{dark_name}.bin').read_bytes()
            light=output.read_bytes()
            (OUT/f'code_page_{target}.raw').write_bytes(light.ljust(8192,b'\0'))
            assert len(dark)==len(light),(name,len(dark),len(light))
            changes=[i for i,(a,b) in enumerate(zip(dark,light)) if a!=b]
            previous=0
            if target==60:
                masks=[0,6,96,102,12,192,204,0]
                assert len(changes)<256
                delta.append(len(changes))
                for i in changes:
                    distance=i-previous; mask=masks.index(light[i])
                    if 0<distance<32: delta.append((mask<<5)|distance)
                    else: delta.extend((mask<<5,i>>8,i&255))
                    previous=i
            else:
                tuples=[(i-j,light[i],light[i+1]) for i,j in zip(changes,[0]+changes)]
                dictionary=sorted(set(tuples))
                assert len(dictionary)<64
                delta.extend(len(changes).to_bytes(2,'big'))
                delta.append(len(dictionary))
                for gap,opcode,mask in dictionary:
                    delta.extend((gap>>8,gap&255,opcode,mask))
                delta.extend(dictionary.index(item) for item in tuples)
        (OUT/'hud-light-delta.bin').write_bytes(delta)
        pending.append(('hud_light_delta',bytes(delta),None))
    packed_code = [(page, pack_page(data)) for page, data in code_pages]
    if PHASE4:
        for page,data in code_pages:
            (OUT/f'code_page_{page}.raw').write_bytes(data)
    for page, stream in sorted(packed_code, key=lambda pair: -len(pair[1])):
        if PHASE4:
            # TY=0 exposes ROM in physical pages 62/63 during bootstrap.
            # Stage their lower-half code in terrain pages, then copy with TY=1.
            pending.append((f"code_{page:02x}", stream, page-16 if page>=62 else page))
            continue
        bank=min((b for b in range(4) if ends[b]+len(stream)<=READABLE_BYTES),key=ends.__getitem__)
        offset=ends[bank]
        place(bank,offset,f"code_{page:02x}",stream)
        ends[bank]+=len(stream)
        streams.append((bank, page, offset))
    if PHASE4:
        # Joint placement avoids greedy fragmentation as game/text streams grow.
        pending.sort(key=lambda item: -len(item[1]))
        if sum(len(data) for _,data,_ in pending)>sum(READABLE_BYTES-e for e in ends):
            raise ValueError(f'Phase 4 streams exceed total readable ROM capacity by {sum(len(data) for _,data,_ in pending)-sum(READABLE_BYTES-e for e in ends)} bytes')
        failed=set()
        remaining_bytes=[sum(len(data) for _,data,_ in pending[i:]) for i in range(len(pending))]
        minimum_item=min(len(data) for _,data,_ in pending)
        # Bound each bank by sums that can actually be formed from the
        # remaining indivisible streams. Near-full banks otherwise generate
        # millions of partitions whose final few bytes cannot be filled.
        reachable=[1]*(len(pending)+1)
        for index in range(len(pending)-1,-1,-1):
            bits=reachable[index+1]
            reachable[index]=bits | (bits<<len(pending[index][1]))
        def fit(index, cursors):
            if index == len(pending):
                return []
            key=(index,tuple(sorted(cursors)))
            if key in failed:
                return None
            if sum(READABLE_BYTES-c for c in cursors if READABLE_BYTES-c>=minimum_item)<remaining_bytes[index]:
                failed.add(key)
                return None
            if sum((reachable[index]&((1<<(READABLE_BYTES-c+1))-1)).bit_length()-1
                   for c in cursors)<remaining_bytes[index]:
                failed.add(key)
                return None
            size = len(pending[index][1])
            tried = set()
            for bank in sorted(range(4), key=lambda b: cursors[b], reverse=True):
                if cursors[bank] in tried or cursors[bank] + size > READABLE_BYTES:
                    continue
                tried.add(cursors[bank])
                updated = cursors[:]
                updated[bank] += size
                rest = fit(index + 1, updated)
                if rest is not None:
                    return [bank] + rest
            failed.add(key)
            return None
        assignment = fit(0, ends)
        if assignment is None:
            raise ValueError("Phase 4 streams do not fit the four readable banks")
        for (name, stream, page), bank in zip(pending, assignment):
            offset = ends[bank]
            place(bank, offset, name, stream)
            ends[bank] += len(stream)
            if page is not None:
                streams.append((bank, page, offset))
        labels=(OUT/'sprite_labels.inc').read_text()
        for segment in segments:
            if segment['name'].startswith('rom_sprite_'):
                variant=int(segment['name'][11:])
                labels=re.sub(rf'p4_draw_{variant} equ \$c000\b',f'p4_draw_{variant} equ ${0xc000+segment["offset"]:04x}',labels)
                labels=re.sub(rf'p4_bank_{variant} equ 0\b',f'p4_bank_{variant} equ {segment["bank"]}',labels)
        (OUT/'sprite_labels.inc').write_text(labels)
        patch=next(s for s in segments if s['name']=='hud_light_delta')
        (OUT/'light_patch.inc').write_text(f'LIGHT_PATCH_BANK equ {patch["bank"]}\nLIGHT_PATCH_PTR equ ${0xc000+patch["offset"]:04x}\n')
        pattern=next(s for s in segments if s['name']=='tile_patterns')
        with (OUT/'light_patch.inc').open('a') as f:
            f.write(f'PATTERN_BANK equ {pattern["bank"]}\nPATTERN_PTR equ ${0xc000+pattern["offset"]:04x}\n')
        final_runtime,final_symbols=assemble('runtime')
        assert all(final_symbols[k]==v for k,v in symbols.items() if not k.startswith(('p4_draw_','p4_bank_','LIGHT_PATCH_','PATTERN_')))
        assert len(final_runtime)==main_bytes+overlay_bytes+len(game)
        symbols=final_symbols
        runtime=final_runtime[:main_bytes+overlay_bytes]
        begin=symbols['RUNTIME_ROM']
        image[begin:begin+len(runtime)]=runtime
    loading_pages = set(range(loading_page, loading_page + 3))
    loading_rt_page = symbols["LOADING_RT_PAGE"]
    loading_pages.update(range(loading_rt_page, loading_rt_page + 3))
    if any(page in loading_pages for _, page, _ in streams):
        raise ValueError("Boot streams overlap the loading framebuffer")
    # Leave four slots for the two cold buffer fills.
    for index, (bank, page, offset) in enumerate(streams, start=1):
        progress = index * (BAR_SLOTS - 4) // len(streams)
        table += [f"        fcb {bank},${page:02x}", f"        fdb ${0xc000+offset:04x}",
                  f"        fcb {progress}"]
    (OUT / "boot.inc").write_text("\n".join(table) + "\n")
    boot, boot_symbols = assemble("boot", "BOOT=1")
    place(0, 0, "bootstrap", boot)
    if image[:2] != b"DK":
        raise ValueError("missing CoCo cartridge autostart signature")
    bank_used = [sum(s["size"] for s in segments if s["bank"] == bank) for bank in range(4)]
    budget = {"bank_used_bytes": bank_used,
              "bank_tail_bytes": [READABLE_BYTES-end for end in ends],
              "runtime_free_bytes": 8192-main_bytes}
    if FULL:
        used = list(range(54)) + [page for page,_ in code_pages] + [56,57,59,60,61] if PHASE4 else list(range(52)) + [page for page,_ in code_pages] + [56,57,60,61,62,63]
        free = [] if PHASE4 else [59] if ROUND else [55,59] if PICKUP else [54,55,59]
        if sorted(used) != [p for p in range(64) if p not in free]:
            raise ValueError("Unexpected maze RAM layout or overlapping pages")
        budget.update(free_pages=free, free_ram_bytes=len(free)*8192,
                      hud_free_bytes=8192-(OUT/"hud_pair.bin").stat().st_size)
    if ROUND:
        budget.update(game_free_bytes=8192-len(game),text_free_bytes=8192-(OUT/'round_text.bin').stat().st_size)
    if PHASE4:
        from round_text import _estimate_save_bytes, _tiled_anchors
        text_save = _estimate_save_bytes(_tiled_anchors()[0][2])
        regions = {
            'resident_state_page56': [('direct_page',0,256),('irq_jump',0x10c,0x10f),
                ('setup_busy',0x140,0x141),('hud_scratch',0x141,0x160),
                ('nearest_flag_cache',0x160,0x162),('hud_mask_context',0x162,0x167),
                ('hud_reveal_count',0x169,0x16a),
                ('light_patch_routine',0x180,0x180+symbols['p4_light_template_end']-symbols['p4_light_template']),
                ('game',0x300,0x380),('phase4',0x380,0x400),
                ('player1',0x500,0x800),('player2',0x800,0xb00),
                ('flags',0x1100,0x1100+330),('rivals',0x1400,0x1470),('smoke',0x1470,0x1495),
                ('occupancy',0x1800,0x1f00),('stack',0x1f00,0x2000)],
            'effects_page59': [('buffer_a',0,13*304),('buffer_b',4096,4096+13*304)],
            'each_car_save_page52_53': [('guard_before',0x10f0,0x1100),
                ('cars',0x1100,0x1100+6*144),('old_cars',0x1460,0x1472),
                ('guard_after',0x14f0,0x1500)],
            'each_owner_page62_63': [('sprite_code',0,0x1000),('metadata',0x1000,0x1100),
                ('static_hud',0x1500,0x1500+static_hud_bytes),
                ('fuel',0x1980,0x1996),('radar',0x1996,0x1996+18*4),
                ('text_metadata',0x1a00,0x1a10),('text_pixels',0x1a10,0x1a10+text_save)]}
        for region, intervals in regions.items():
            intervals.sort(key=lambda item:item[1])
            assert all(0<=start<end<=8192 for _,start,end in intervals),region
            assert all(a[2]<=b[1] for a,b in zip(intervals,intervals[1:])),region
        assert symbols['p4_rivals']==0x1400 and symbols['flag_table']==0x1100
        assert symbols['p4_fx_record']+2<=0x400
        (OUT/'layout-audit.json').write_text(json.dumps({'passed':True,'physical_pages_used':sorted(used),
            'physical_pages_free':free,'regions':regions,
            'boot_scratch':'$0180..$03ff is reused only after the loader returns',
            'effect_record_bytes':304,'effect_records_per_buffer':4},indent=2)+'\n')
    ROM.write_bytes(image)
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "build.json").write_text(json.dumps({
        "rom_bytes": len(image), "sha256": digest, "segments": segments, "symbols": symbols,
        "budget": budget, "boot_symbols": boot_symbols,
    }, indent=2) + "\n")
    print(f"{ROM.relative_to(ROOT)}: {len(image)} bytes, SHA-256 {digest}")
    for bank, used_bytes in enumerate(bank_used):
        print(f"  GMC bank {bank}: {used_bytes} bytes used")


if __name__ == "__main__":
    main()
