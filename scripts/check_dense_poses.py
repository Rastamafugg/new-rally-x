"""Host-only size and decode trial for replacing the two cardinal pose pages."""
import csv
import json
from pathlib import Path
from compile_scroll_demo import ROOT, pack_page


def unpack(stream):
    data = bytearray()
    pos = 0
    while pos < len(stream):
        tag = stream[pos]
        pos += 1
        n = (tag & 127) + 1
        if tag & 128:
            data.extend([stream[pos]] * n)
            pos += 1
        else:
            data.extend(stream[pos:pos+n])
            pos += n
    assert len(data) == 8192 and pos == len(stream)
    return data


def place(sizes, tails):
    if not sizes:
        return []
    for bank, space in enumerate(tails):
        if sizes[0] <= space:
            rest = tails.copy()
            rest[bank] -= sizes[0]
            result = place(sizes[1:], rest)
            if result is not None:
                return [bank] + result
    return None


def main():
    source = ROOT/'build/pose-cost'
    target = ROOT/'build/maze-capacity'
    manifest = json.loads((target/'build.json').read_text())
    rows = {}
    with (source/'poses.csv').open(newline='') as f:
        for row in csv.DictReader(f):
            key = int(row['pose_index']), int(row['shift'])
            if row['animation_id'].endswith('_pose_ring'):
                rows.setdefault(key, {})[row['actor']] = row['routine_id']
    assert len(rows) == 24
    pages = [bytearray() for _ in range(5)]
    locations = []
    for key, actors in sorted(rows.items()):
        def code(actor, kind):
            return (source/'routines'/f'{actors[actor]}_{kind}.bin').read_bytes()
        a, b = (code(actor,'draw') for actor in ('player_car','red_car'))
        undo = code('red_car','undo')
        assert len(a)==len(b) and code('player_car','undo')==undo
        index = min(range(len(pages)),key=lambda i:len(pages[i]))
        page = pages[index]
        start = len(page)
        page.extend(a + bytes(x^y for x,y in zip(a,b)) + undo)
        assert len(page)<=8192
        locations.append((key,index,start,a,b,undo))
    # Each entry supplies a page, base offset and length. The second draw
    # begins at base+length and shared undo at base+2*length.
    table = bytearray()
    for key,index,start,a,b,undo in locations:
        table.extend(bytes([index])+start.to_bytes(2,'big')+len(a).to_bytes(2,'big'))
    streams = [pack_page(page.ljust(8192,b'\0')) for page in pages]
    decoded = [unpack(stream) for stream in streams]
    for key,index,start,a,b,undo in locations:
        n = len(a)
        page = decoded[index]
        for i in range(n):
            page[start+n+i] ^= page[start+i]
        assert page[start:start+2*n+len(undo)]==a+b+undo
    tails = manifest['budget']['bank_tail_bytes'].copy()
    for s in manifest['segments']:
        if s['name'] in ('code_34','code_35'):
            tails[s['bank']] += s['size']
    tails[0] -= len(table)
    sizes = list(map(len,streams))
    banks = place(sizes,tails)
    if banks is None:
        raise ValueError('No placement with existing terrain and HUD')
    for size, bank in zip(sizes,banks):
        tails[bank] -= size
    result = dict(capacity_rom=manifest['sha256'], decoded_pairs_checked=len(locations),
                  page_bytes=list(map(len,pages)), stream_bytes=sizes, banks=banks,
                  table_bytes=len(table), bank_tails=tails, free_whole_pages=0,
                  directory_growth_in_boot_gap=12,
                  exclusions=['6809 XOR expansion code','new sprite dispatch code'])
    (target/'dense-poses.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
