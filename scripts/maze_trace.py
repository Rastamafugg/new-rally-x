"""MAME debugger markers shared by normal and six-car maze runs."""
import re
from verify_scroll_demo import PHASES, PHASE_NAMES

values = dict(clock='totalcycles', x='w@31', y='w@33', vx='w@35', vy='w@37',
              screen_x='b@41', direction='b@3b', distance='w@25', tick='b@7', surface='b@3f', refill='b@73',
              keys='b@c', mode='b@20', flash='b@30', field='b@22', manual='b@9', cx='b@39', cy='b@3a', progress='b@3c', step_mode='b@74')
values.update(rfrac='b@24', pfrac='b@2d', moved='b@b1')
for car in range(1,6):
    values[f'car{car}'] = f'w@{0x40+3*car:x}'

def write_markers(OUT, symbols, extra=()):
    debug = OUT/'maze.cmd'
    markers = [
        f'bp {symbols[label]:x},1,{{logerror "STAGE {i} %d",totalcycles;g}}'
        for i,label in enumerate(PHASES[:-1])
    ]
    markers.append(f'bp {symbols["draw_visible"]:x},1,{{logerror "VISIBLE";g}}')
    markers.extend(extra)
    debug.write_text('\n'.join(markers) + '\n' + 'bp %x,1,{logerror "MAZE %s",%s;g}\ng\n' % (
        symbols['flip_end'], ' '.join(['%d']*len(values)), ','.join(values.values())))
    return debug


def read_frames(OUT, *, branch_cycles=3, min_visible=1):
    frames = []
    stamps = []
    visible = 0
    # MAME logerror concatenates successive records without line breaks.
    records = r'STAGE \d+ \d+|VISIBLE|MAZE' + r' \d+' * len(values)
    for line in re.findall(records, (OUT/'error.log').read_text()):
        if line.startswith('STAGE '):
            _, stage, clock = line.split()
            assert int(stage) == len(stamps), line
            stamps.append(int(clock))
        elif line.startswith('VISIBLE'):
            visible += 1
        elif line.startswith('MAZE '):
            assert len(stamps) == len(PHASES)-1 and min_visible <= visible <= 6
            frame = dict(zip(values, map(int, line.split()[1:])))
            stamps.append(frame['clock'])
            costs = [b-a for a,b in zip(stamps, stamps[1:])]
            assert min(costs) > 0
            frame['cycles'] = dict(zip((*PHASE_NAMES, 'wait', 'flip'), costs))
            if frames:
                assert sum(costs) + branch_cycles == frame['clock'] - frames[-1]['clock']
            frame['visible'] = visible
            frames.append(frame)
            stamps = []
            visible = 0
    return frames
