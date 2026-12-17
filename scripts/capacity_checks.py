"""Independent checks for the scripted Phase 1 workload."""
import re


def markers(sym, options):
    probes = [f'bp {sym["choose_surface"]:x},1,{{b@b8={options};g}}']
    for label, tag, values in [
            ('capacity_event','ACT', [f'w@0{sym["cap_actors"]+3*i:x}' for i in range(7)]),
            ('get_new','DOT', [f'w@0{sym["cap_dots"]+3*i:x}' for i in range(9)]),
            ('cap_write','PSG',['totalcycles']),
            ('cap_clear','PATCH',['a','x']),
            ('draw_sprites','STATE',['b@b9','b@ba','b@b00c','b@bc'])]:
        probes.append(f'bp {sym[label]:x},1,{{logerror "{tag} '+ ' '.join(['%d']*len(values)) + '",'+','.join(values)+';g}')
    return probes


def verify(frames,out,options,reverse):
    from compile_scroll_demo import FLAGS, MAZE
    assert len(FLAGS)==10 and all(MAZE['layout']['rows'][y][x]=='.' for x,y in FLAGS)
    log = (out/'error.log').read_text()
    def records(tag,n):
        return [list(map(int,row.split()[1:])) for row in re.findall(tag+r' \d+'*n,log)]
    actors = records('ACT',7)
    dots = records('DOT',9)
    states = records('STATE',4)
    assert len(actors)>=len(frames) and len(dots)>=2*len(frames) and len(states)>=len(frames)
    for i,f in enumerate(frames):
        expected = [(12+30*j)*256+17+((-f['distance']+24*j)&126) for j in range(7)]
        assert actors[i]==expected,(i,actors[i],expected)
        gone,_,count,group = states[i]
        assert group==f['distance']&64
        slots = [4,3,2,6,5] if group else [4,3,2,1,0]
        assert [f[f'car{j}'] for j in range(1,6)]==[expected[j] for j in slots]
        assert count == (21 if gone else 24)
        for j,pos in enumerate(expected,1):
            y,x=divmod(pos,256)
            cy=(f['vy']+y+8)//24
            cx=(f['vx']+x+8)//24
            assert dots[2*i][j]==((cy-29)&255)*256+((cx-15)&255),(i,j,dots[2*i])
        assert dots[2*i][8]==0x0302
        assert dots[2*i]==dots[2*i+1]
    assert {s[3] for s in states}=={0,64}
    times = [s[0] for s in records('PSG',1)]
    if options&2:
        assert not times
    else:
        assert 8*len(frames)<=len(times)<=8*(len(frames)+1)
    gap=min((b-a for a,b in zip(times,times[1:])),default=None)
    assert gap is None or gap>=15
    patch = records('PATCH',2)
    if options&1:
        assert not patch and not any(s[0] for s in states)
    elif not reverse or patch:
        assert sorted(patch)==sorted([[0,16596],[16,16596],[8,16596],[24,16595],[32,16595],[40,16595]]),patch
        assert states[-1][:2]==[1,0]
    return dict(actors=8,slots=6,initial_flags=10,psg_gap=gap,patch_pages=patch,
                screenshots=screen_checks(frames,out,actors,states))

def screen_checks(frames, out, actors, states):
    from PIL import Image, ImageChops
    from compile_scroll_demo import OUT, PALETTE, gime_rgb, load_hud, vehicle
    colors = [gime_rgb(c) for c in PALETTE]
    entries, anchors = load_hud()
    cars = {(r,d):vehicle(1+r,d) for r in (0,1) for d in range(4)}
    pixels = bytes(c for v in (OUT/'terrain.bin').read_bytes() for c in (v>>4,v&15))
    world = Image.frombytes('P',(768,1344),pixels)
    world.putpalette([v for rgb in colors for v in rgb])
    world = world.convert('RGB')

    def reference(i):
        f = frames[i]
        x,y = f['vx'],f['vy']
        im = world.crop((x,y,x+320,y+225))
        if states[i][0]:
            im.paste(colors[8],(408-x,768-y,432-x,792-y))
        for row,col,byte in entries:
            im.putpixel((224+2*col,row),colors[byte>>4])
            im.putpixel((225+2*col,row),colors[byte&15])
        fx,fy = anchors['fuel']
        for k in range(22):
            im.paste(colors[3 if k+((f['tick']>>3)&15)<22 else 15],(2*fx+2*k,fy,2*fx+2*k+2,fy+1))
        rx,ry = anchors['radar']
        def dot(cx,cy,c):
            u,v = 2*(rx+cx),ry+2*cy
            im.paste(colors[c],(u,v,u+2,v+2))
        if not states[i][0]:
            dot(17,32,3)
        for pos in actors[i]:
            dot((x+(pos&255)+8)//24,(y+(pos>>8)+8)//24,11)
        d = f['direction']
        dot((f['x']+8-(d==2))//24,(f['y']+8-(d==3))//24,0 if f['field']&8 else 1)
        for j in reversed(range(6)):
            if j:
                sy,sx = divmod(f[f'car{j}'],256)
            else:
                sx,sy = f['screen_x'],f['y']-y
            for dy,row in enumerate(cars[bool(j),2 if j else d]):
                for dx,c in enumerate(row):
                    if c is not None:
                        im.putpixel((sx+dx,sy+dy),colors[c])
        return im.resize((640,225),0)

    matched,split = [],[]
    for n,tick in re.findall(r'STAMP (\d+) (\d+)',(out/'maze.log').read_text()):
        with Image.open(out/f'sample_{int(n):04d}.png') as raw:
            screen = raw.convert('RGB').crop((0,8,640,233))
        previous = None
        boundary = False
        for i,f in enumerate(frames):
            if (int(tick)-f['tick'])%256 > 2:
                continue
            bounds = ImageChops.difference(reference(i),screen).getbbox()
            if not bounds:
                matched.append(i)
                break
            if previous and previous[0]==i-1:
                old = previous[1]
                boundary |= old[3]<=bounds[1] or bounds[3]<=old[1]
            previous = i,bounds
        else:
            assert boundary, (n,tick,previous)
            split.append(int(n))
    assert len(matched)>20
    if states[-1][0]:
        assert {states[i][0] for i in matched}=={0,1}
    return dict(exact=len(matched),split=len(split))
