"""Pixel proofs from source arcade screenshots and actual MAME RGB captures."""
import json
from collections import Counter
from PIL import Image
from compile_scroll_demo import OUT,ROOT,COLORS,PALETTE,gime_rgb,ink,vehicle


def locate(image,points,width,height):
    pixels=image.load()
    # Rare colours reject candidates early. A logical pixel spans two RGB
    # screen pixels horizontally on the CoCo's 640x240 MAME RGB snapshot.
    counts=Counter(c for _,_,c in points)
    points=sorted(points,key=lambda p:counts[p[2]])
    for y in range(8,image.height-height+1):
        for x in range(0,448-width*2+1,2):
            if all(pixels[x+2*dx,y+dy]==c and pixels[x+2*dx+1,y+dy]==c for dx,dy,c in points):
                return [x,y,width*2,height]
    return None


def verify():
    palette=[gime_rgb(p) for p in PALETTE]
    result={}
    for name,source,xy,shot in (
        ('cloud','smoke',(86,104),'shot_smoke_24x24.png'),
        ('impact','crash',(112,104),'shot_crash_24x24.png')):
        data=(OUT/(name+'.bin')).read_bytes()
        assert len(data)==288
        indices=[p for byte in data for p in (byte>>4,byte&15)]
        crop=Image.open(ROOT/f'assets/arcade/screens/round1-{source}.png').convert('RGB').crop((*xy,xy[0]+24,xy[1]+24))
        # Compare PROM colour identities: the source PNG and extracted PROM
        # resistor model differ slightly in RGB, as does the CoCo palette.
        source_indices=[ink(min(range(16),key=lambda i:sum((a-b)**2 for a,b in zip(rgb,COLORS[i])))) for rgb in crop.getdata()]
        assert source_indices==indices,(name,'arcade shape/colour-group mismatch')
        points=[(i%24,i//24,palette[p]) for i,p in enumerate(indices)]
        match=locate(Image.open(OUT/shot).convert('RGB'),points,24,24)
        assert match,(name,'full 24x24 MAME RGB pattern missing')
        result[name]={'source_crop':[*xy,24,24],'source_pixels_matched':576,
                      'mame_rgb_rectangle':match,'mame_logical_pixels_matched':576,'screenshot':shot}
    for path in sorted((OUT/'effects').glob('diag_*.png')):
        image=Image.open(path).convert('RGB')
        for body in (1,2):
            for direction in range(4,12):
                points=[(x,y,palette[p]) for y,row in enumerate(vehicle(body,direction)) for x,p in enumerate(row) if p is not None]
                match=locate(image,points,16,16)
                if match:
                    image.save(OUT/'shot_turn_diag.png')
                    result['diagonal']={'actor':'player' if body==1 else 'rival','direction_code':direction,
                        'mame_rgb_rectangle':match,'opaque_pixels_matched':len(points),
                        'opaque_black_tires_matched':sum(c==(0,0,0) for _,_,c in points),
                        'screenshot':'shot_turn_diag.png','source_capture':path.name}
                    result['passed']=True
                    (OUT/'visual-verification.json').write_text(json.dumps(result,indent=2)+'\n')
                    return result
    raise AssertionError('No exact arcade diagonal sprite in MAME RGB captures')


if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
