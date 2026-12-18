"""Compile the fixed Round 1 object table and sparse road repairs."""
def round_assets(out,flags,scene,pages,road):
    from compile_scroll_demo import MAZE, tile, packed
    assert len(flags)==10
    data = bytearray()
    dirty=set()
    for (x,y),kind in flags.items():
        assert MAZE['layout']['rows'][y][x]=='.'
        tx,ty=3*x,3*y
        assert ty%32<=26   # all three tile rows in the same mirror region
        data.extend((x,y,3 if kind==4 else kind,48+ty//64))
        data.extend((0x4000+(ty%64)*128+tx).to_bytes(2,'big'))
        for j in range(3):
            pos=(ty+j)*128+tx
            data.extend(pages[pos:pos+3])
        for parity in (0,1):
            copies=[]
            for align in (0,1):
                row=(ty+32*(parity^align))%64
                page=24*align+row//4
                addr=0x4000+(row%4)*2048+tx*4+8-align
                copies.append((page,addr))
                if row<29:
                    copies.append((page+16,addr))
            assert len(copies)==3
            for page,addr in copies:
                data.append(page)
                data.extend(addr.to_bytes(2,'big'))
        for j in range(24):
            pos=(24*y+j)*384+12*x
            for i,b in enumerate(scene[pos:pos+12]):
                if b!=0x88:
                    dirty.add(256*j+(i&~1))
    assert len(data)==330
    (out/'round_flags.bin').write_bytes(data)
    (out/'round_clear.inc').write_text(f'round_road equ {road}\n'+
        ''.join(f'        std {offset},x\n' for offset in sorted(dirty)))
    # Central smoke and explosion tiles. The compact overlay is clipped
    # as a unit before it can enter the status panel.
    for name,code in [('cloud',193),('impact',184)]:
        (out/f'{name}.bin').write_bytes(b''.join(packed(r) for r in tile(code,0x47)))
