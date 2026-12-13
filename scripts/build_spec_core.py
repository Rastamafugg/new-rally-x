#!/usr/bin/env python3
"""Build the four core extraction specifications from local, hashed evidence.

Run with either Windows Python or WSL Python. No network access or emulator is
required. --check validates existing output without rewriting it. Structured
tables use scalar Action arguments (the schema's portable operation interface).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
from fractions import Fraction
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ROLES = ('hardware', 'mazes', 'mechanics', 'audio')


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8-sig'))


def hx(n):
    return f'${n:04X}'


def ev(*addresses, status='disassembled', notes=None):
    result = {'status': status}
    if addresses:
        result['rom_addresses'] = list(dict.fromkeys(addresses))
    if notes:
        result['notes'] = notes
    return result


def literal(value):
    return {'literal': value}


def flatten(value, prefix=''):
    """Losslessly expose nested source records through schema Scalar arguments."""
    if isinstance(value, dict):
        return {key: val for k, v in value.items()
                for key, val in flatten(v, prefix + re.sub(r'[^A-Za-z0-9_.-]', '_', str(k)) + '_').items()}
    if isinstance(value, list):
        return {key: val for i, v in enumerate(value)
                for key, val in flatten(v, prefix + str(i) + '_').items()}
    return {prefix.rstrip('_') or 'value': literal(value)}


def action(operation, **args):
    return {'operation': operation, 'args': flatten(args)}


def rule(id, notes, *addresses, status='disassembled', when=True, **args):
    return {'id': id, 'when': when,
            'actions': [action(id, **args)], 'evidence': ev(*addresses, status=status, notes=notes)}


def predicate(name, **args):
    return {'predicate': name, 'args': flatten(args)}


def time(n):
    return {'value': n, 'unit': 'arcade_frames'}


def freq(n, d=1):
    return {'numerator': n, 'denominator': d, 'hz': n / d}


def dim(w, h, unit='px'):
    return {'w': w, 'h': h, 'unit': unit}


def coord(x, y, unit='tiles'):
    return {'x': x, 'y': y, 'unit': unit}


def rect(w, h):
    return dict(coord(0, 0, 'px'), w=w, h=h)


def asset(path):
    data = (ROOT / path).read_bytes()
    return {'path': path, 'sha256': hashlib.sha256(data).hexdigest()}


def field(id, mask, meaning):
    return {'id': id, 'name': id.replace('_', ' '), 'mask': f'${mask:02X}', 'meaning': meaning}


def register(id, address, meaning, mask=255):
    return {'id': id, 'address': hx(address), 'access': 'write', 'width_bits': 8,
            'fields': [field(id + '_value', mask, meaning)]}


def refresh():
    # listxml prints a six-decimal frequency. Preserve exactly that stated value;
    # dynamic probes separately measure 2000/33 Hz, not this rounded XML value.
    display = ET.parse(ROOT / 'build/nrallyx-re/mame-listxml.xml').find('.//display')
    value = Fraction(display.attrib['refresh'])
    return freq(value.numerator, value.denominator)


def hardware(tables):
    memory = []
    def region(id, start, end, kind, access, description):
        memory.append({'id': id, 'name': id.replace('_', ' '), 'cpu_id': 'maincpu',
                       'range': {'start': hx(start), 'end': hx(end)}, 'kind': kind,
                       'access': access, 'description': description, 'evidence': ev(notes='MAME rallyx_map; z80-analysis.md hardware memory map.')})
    for args in [
        ('program_rom', 0, 0x3fff, 'rom', 'read', 'Split-loaded 16 KiB Z80 program; SHA-256 ' + read('assets/arcade/rom-manifest.json')['program_rom']['sha256']),
        ('hud_codes',0x8000,0x83ff,'vram','read_write','HUD/radar tile codes; hidden columns carry game variables; six sprite packets at $8014-$801F.'),
        ('background_codes',0x8400,0x87ff,'vram','read_write','32x32 row-major background tile codes.'),
        ('hud_attributes',0x8800,0x8bff,'attribute_ram','read_write','HUD attributes, sprite second bank, hidden pointer/audio RAM.'),
        ('background_attributes',0x8c00,0x8fff,'attribute_ram','read_write','Color bits 0..5; bit5 priority; flip bits6..7, hardware X flip inverted.'),
        ('work_ram',0x9800,0x9fff,'work_ram','read_write','Runtime 56x32 cell grid at $9800-$9EFF; $9F00 edge sentinel; remaining allocation unresolved; service save area.'),
        ('io_window',0xa000,0xa187,'io','read_write','Read/write direction selects input ports, WSG, watchdog, scroll and output latches; holes are not RAM.'),
        ('p1_read',0xa000,0xa000,'io','read','P1 active-low input.'),
        ('radar_attributes',0xa000,0xa00f,'io','write','Radar dot attributes; visible slots 4..15.'),
        ('p2_watchdog',0xa080,0xa080,'io','read_write','Read P2; write resets watchdog.'),
        ('dsw_read',0xa100,0xa100,'io','read','DIP switches.'),
        ('wsg_registers',0xa100,0xa11f,'io','write','Namco three-voice waveform generator low-nibble registers.'),
        ('scroll_x',0xa130,0xa130,'io','write','X=high byte of scroll accumulator $804C.'),
        ('scroll_y',0xa140,0xa140,'io','write','Y=negated high byte of $804E.'),
        ('nop_a170',0xa170,0xa170,'io','write','MAME no-op; board purpose and live writer unresolved.'),
        ('output_latches',0xa180,0xa187,'io','write','Bit0: bang falling edge, IRQ enable/ack, sound request (MAME no-op), flip, P1 lamp, P2 lamp, active-low lockout, coin meter.'),
        ('irq_vector_port_00',0,0,'io','write','Z80 I/O space, not memory space: port $00 sets IM0 $F7 / service IM2 $FE vector and clears asserted line.')]: region(*args)
    sprite_fields = []
    for offset, id, mask, meaning in [
        (0,'code',252,'For even o=$14..$1E: code=mem[$8000+o]>>2.'),
        (0,'flip_x',1,'Sprite X flip.'),(0,'flip_y',2,'Sprite Y flip.'),
        (1,'x_low',255,'X=mem[$8001+o]+256*bit7(mem[$8801+o]).'),
        (2,'y',255,'Second bank $8800+o; Y=241-mem[$8800+o].'),
        (3,'color',63,'Second bank $8801+o; color=byte&$3F.'),
        (3,'x_high',128,'Second bank $8801+o; ninth X bit.')]:
        sprite_fields.append(dict(field(id,mask,meaning),byte_offset=offset))
    radar_fields = [field('x_low',255,'X=mem[$8034+i]+256*(1-bit0(attr)); i=0..11.'),
                    field('y',255,'Y=253-mem[$8834+i].'),
                    field('pattern',14,'attr=mem[$A004+i]; pattern=((attr&$0E)>>1) XOR 7; graphics plus palette determine RGB.')]
    chips = []
    wsg = [register('wsg_' + f'{i:02x}',0xa100+i,'Low nibble only; waveform select low3 bits. See audio sound driver.') for i in range(32)]
    chips.append({'id':'namco_wsg','model':'Namco 3-voice WSG','clock':freq(96000),'voices':3,'registers':wsg,'evidence':ev('$29BC','$2A01')})
    ports=[]
    for side,addr in [('p1',0xa000),('p2',0xa080)]:
        bits=[]
        for mask,name in [(1,'service_credit' if side=='p1' else 'cocktail'),(2,'smoke'),(4,'left'),(8,'right'),(16,'down'),(32,'up'),(64,'start'),(128,'coin')]:
            bits.append({'id':side+'_'+name,'name':name,'mask':f'${mask:02X}','active':'low','evidence':ev('$118A','$16C5')})
        ports.append({'id':side,'address':hx(addr),'width_bits':8,'bits':bits})
    dips=[]
    for name,mask,desc in [('service',1,'0=on; 1=off.'),('bonus',6,'$00 none; $02/$04/$06 thresholds depend on starting lives. Exact matrix in mechanics.'),('difficulty_lives',56,'XML/service 3,4,1,2,3,1,2,3 lives and Easy,Easy,Medium,Medium,Medium,Hard,Hard,Hard. Paid setup uses bit$08 only: 3 or 4 lives; dynamic matrix confirms divergence.'),('coinage',192,'$00 free play; $40 2C/1C; $80 1C/2C; $C0 1C/1C.')]:
        dips.append({'id':name,'name':name,'mask':f'${mask:02X}','active':'low','description':desc,'evidence':ev('$0505','$0563',notes=desc)})
    return {'schema':'arcade-extraction-v1','cpus':[{'id':'maincpu','model':'Zilog Z80','role':'main','clock':freq(3072000),'address_bits':16,'data_bits':8,'evidence':ev(notes='MAME listxml maincpu clock=3072000.')}],
        'clocks':{k:{'frequency':f,'source':src,'evidence':ev(notes=src)} for k,f,src in [('cpu',freq(3072000),'MAME listxml'),('wsg',freq(96000),'MAME listxml'),('arcade_refresh',refresh(),'MAME listxml exact printed decimal 60.606060 Hz'),('measured_arcade_refresh',freq(2000,33),'dynamic-probe-report.json frame_rate_hz; unrounded board cadence')]},
        'refresh_rate':refresh(),'memory_map':memory,
        'video':{'visible_resolution':dim(288,224),'total_resolution':dim(384,264),'orientation':{'rotation_degrees':0,'flip_x':False,'flip_y':False},
            'tilemaps':[{'id':id,'grid':dim(32,32,'tiles'),'tile_size':dim(8,8),'tile_memory_id':codes,'attribute_memory_id':attrs,'scroll_register_ids':scroll,'wrap_x':True,'wrap_y':True,'evidence':ev('$150C','$20E5',notes='Visible y=16..239; upright background x=0..223 and HUD x=224..287; flip swaps sides; MAME X alignment +3 px.')} for id,codes,attrs,scroll in [('background','background_codes','background_attributes',['scroll_x','scroll_y']),('hud','hud_codes','hud_attributes',[])]],
            'scroll_registers':[register('scroll_x',0xa130,'high(mem16[$804C]); 3-pixel MAME tilemap alignment.'),register('scroll_y',0xa140,'-high(mem16[$804E]) modulo256.')],
            'sprite_hardware':[{'id':'sprites','memory_region_id':'hud_codes','max_sprites':6,'max_sprites_per_scanline':None,'entry_bytes':4,'sprite_size':dim(16,16),'fields':sprite_fields,'draw_order':'descending','evidence':ev('$021E','$026B',notes='Two physically separate banks; byte offsets2/3 in logical packet denote $8800 bank. Scanline limitation unresolved.')}],
            'radar_dot_hardware':{'memory_region_id':'hud_codes','max_dots':12,'dot_size':dim(4,4),'fields':radar_fields,'registers':[register('radar_attr_'+str(i),0xa004+i,'Bit0 inverted ninth X bit; bits1..3 inverted pattern selector.',15) for i in range(12)],'evidence':ev('$02F4','$0369')},
            'palette_pipeline':{'palette_entries':32,'color_encoding':'RGB888; R/G weights33,71,151; B weights81,174; palette PROM bits R0..2 G3..5 B6..7. Lookup index=(color*4+2bpp_pixel); PROM&15; radar pens use separate indirect palette16..31.',
                'provenance_assets':[asset('assets/arcade/proms.json')],
                'stages':[{'id':'lookup','kind':'lookup','input':'64 color groups x4 pixel values','output':'nrx1-7.8p entry &15','path':'assets/arcade/proms.json','evidence':ev(notes='Decoded color_lookup and MAME rallyx_palette.')},{'id':'palette','kind':'resistor_ladder','input':'nrx1-1.11n 32 bytes','output':'RGB using red/green [33,71,151], blue [81,174]','path':'assets/arcade/proms.json','evidence':ev(notes='rom-manifest.json palette_weights_confirmed.')}], 'evidence':ev(notes='PROM pipeline from decoded artifacts; unused rx1-2.4n/rx1-3.7k are not color sources.')},'evidence':ev(notes='MAME rallyx hardware/video and local Z80 dossier; total raster384x264 from board timing.')},
        'sound':{'chips':chips,'discrete_channels':[{'id':'bang','kind':'sample','trigger_register_id':None,'source':None,'evidence':ev('$28AB','$28BF',notes='$A180 bit0 falling edge; 128 measured edges. Sample duration unresolved with sound disabled.')}],'evidence':ev('$2580')},
        'input_ports':ports,'dip_switch_ports':[{'id':'dsw','address':'$A100','width_bits':8,'bits':dips}]}


def mazes(t, probes):
    records=[]
    # Maze schema has no arbitrary metadata fields. Decoder notes hold a JSON
    # object for the complete source lookup tables and proven runtime split.
    decoder={'cell_expansion':{'tiles':[3,3],'pixels':[24,24],'source_tile_pixels':[8,8]},
             'wall_tables':t['lookup_tables'],'exclusion_anchors':t['exclusion_anchors'],
             'unresolved_coordinate_blocks':[dict(b,evidence=ev(b['start_address'],status='unresolved',notes='No identified gameplay consumer; runtime proof below is limited to captured runs.')) for b in t['unresolved_coordinate_blocks']],
             'dynamic_watched_reads':{k:v['measurements']['watched_reads']['3500_357f'] for k,v in probes['runs'].items() if 'watched_reads' in v.get('measurements',{})},
             'attract_display_steering_split':probes['runs']['attract']['measurements']['maze'],
             'radar_upright':{'x_low':'(2*mazeX+$E0)&$FF','attr_bit0':'1-carry(2*mazeX+$E0)','y_register':'$9D-2*mazeY; mazeY=$64 ->0','hardware_xy':'X=x_low+256*(1-attr_bit0); Y=253-y_register'},
             'radar_flipped':{'x_low':'($41-2*mazeX)&$FF','attr_bit0':1,'y_register':'($5F+2*mazeY)&$FF; mazeY=$64 ->0'},
             'flag_radar':'address=$8180+32*(x>>2)+(((y>>2)+4)&7); attr=address+$0800; attr6=y bit1; attr7=x bit1',
             'round_map_formula':'$30+(((internal_round-1)>>2)&3); displayed_round=internal_round-1; 16-round cycle',
             'coordinate_unit':'One tiles coordinate here denotes one 24px logical maze cell, not an 8px display tile.',
             'wall_descriptor':'OR masks[$2531+dy*3+dx] for occupied 3x3 neighbors; if zero emit $87; renderer masks features through $2505-$2528 and selects $2529-$2530.',
             'flags':'Runtime PRNG only: reject terrain/outside; strict absolute dx/dy limits flag4 rock3 anchor5. Indices0..7 normal,8 lucky,9 special; no fixed flag table.',
             'enemy_spawn_rules':'First five slots initialize x13,15,17,19,21 at y52; RST$10 ($0010-$0022) adjusts counts1/2, then $0AFA-$0B09 adjusts counts3/4. Last three initialize x15,17,13 at y100; count>=6 moves count-5 slots from$8128 to y1. Exact final positions by count below. y100 is off-map sentinel, not a road cell.',
             'enemy_spawns_by_count':{str(n):enemy_spawns(n) for n in range(1,9)}}
    for i,m in enumerate(t['mazes']):
        assert len(m['rows'])==56 and all(len(row)==32 and set(row)<=set('#.') for row in m['rows'])
        rocks=t['rocks']['candidate_tables'][i]['candidates'] if i<4 else []
        records.append({'id':f'maze_{i}' if i<4 else 'maze_4_demo','name':f'Maze page {m["page_base"]}', 'rom_address':m['page_base'],
            'decoding_rule':{'encoding':'packed_bits','bytes_per_row':4,'bits_per_tile':1,'bit_order':'msb_first','decoder_id':'maze_cell_decoder','notes':json.dumps(decoder if i==0 else {'shared_decoder':'maze_0','terrain':'byte=page+4*y+(x>>3); bit7-(x&7);1=wall'},sort_keys=True)},
            'layout':{'encoding':'row_strings','rows':m['rows']},'player_spawn':{'position':coord(15,50),'facing':'up','actor_id':'player'},
            'enemy_spawn_points':[{'position':coord(x,y),'facing':'up' if i<5 else 'down','actor_id':'red_car'} for i,(x,y) in enumerate(enemy_spawns(8))],
            'rocks':{'fixed':[],'candidates':[coord(r['x'],r['y']) for r in rocks],
                     'count_by_round':[{'when':{'first_round':r['displayed_round'],'last_round':r['displayed_round']},'count':r['rocks'],'evidence':ev(r['start_address'])} for r in t['round_setup_records'] if i<4 and ((r['displayed_round']//4)&3)==i], 'selection_rule_id':'rock_prng_selection'},
            'flag_placement_groups':[], 'evidence':ev(m['page_base'],'$090E','$14E0',notes='56 rows x32 logical cells; 3x3 display tiles per cell. Enemy points are count8 final positions; exact count-dependent staging including off-map sentinels is in shared decoder notes. Demo page is steering-only in observed attract run.')})
    return {'schema':'arcade-extraction-v1','grid':{'tiles':dim(32,56,'tiles'),'pixels':dim(768,1344),'tile_size':dim(24,24)},
        'tile_encoding_legend':{'#':{'kind':'wall','passable':False,'description':'ROM bit1; decoded neighborhood descriptor.'},'.':{'kind':'road','passable':True,'description':'ROM bit0; objects overlaid separately.'}},
        'scroll_bounds':{'camera':rect(224,224),'world':rect(768,1344),'wrap_x':False,'wrap_y':False},
        'radar_projection':{'input_unit':'tiles','output_unit':'px','x':{'x_multiplier':2,'y_multiplier':0,'offset':224,'divisor':1,'rounding':'truncate'},'y':{'x_multiplier':0,'y_multiplier':2,'offset':96,'divisor':1,'rounding':'truncate'},'output_origin':coord(0,0,'px'),'evidence':ev('$0317','$0369',notes='Upright physical coordinates before screen crop; flipped and sentinel case are in maze_0 decoder notes.')},
        'mazes':records,'round_to_maze':[{'when':{'first_round':r,'last_round':r},'maze_id':'maze_'+str((r//4)&3),'evidence':ev('$1B24','$1B3F',notes='Repeats modulo16 displayed rounds.')} for r in range(1,17)]}


def mechanics(t,p):
    doc={'schema':'arcade-extraction-v1'}
    dossier=(ROOT/'build/nrallyx-re/z80-analysis.md').read_text(encoding='utf-8')
    # Retain every documented VRAM and work-RAM allocation, including gaps and
    # aliases. Span coverage entries explicitly avoid claiming unknown semantics.
    section=dossier.split('## Work RAM and runtime variables')[1].split('### Shared actor record')[0]
    ram=[]
    for line in section.splitlines():
        if not line.startswith('| $'):continue
        cells=line.split('|'); addresses=cells[1]; role=cells[2].strip()
        spans=list(re.finditer(r'\$([0-9A-F]{4})(?:[–-]\$([0-9A-F]{4}))?',addresses))
        for j,m in enumerate(spans):
            start=int(m[1],16); end=int(m[2] or m[1],16)
            ram.append({'id':f'ram_{start:04x}_{len(ram)}','cpu_id':'maincpu','address':hx(start),'size_bytes':end-start+1,'type':{'type':'bytes'},'role':role,'reset_scope':'boot','evidence':ev(notes='z80-analysis.md allocation table; reset_scope boot denotes allocation initialization, finer field resets follow rules. ' + ('Unresolved subfields explicitly retained.' if 'unresolved' in role.lower() else ''))})
    for start,end,name in [(0x8000,0x83ff,'HUD code bank including hidden software fields and downward stack'),(0x8400,0x87ff,'background tile codes'),(0x8800,0x8bff,'HUD attributes including hidden software pointer/audio fields'),(0x9800,0x9eff,'runtime cell grid')]:
        ram.append({'id':f'bank_{start:04x}','cpu_id':'maincpu','address':hx(start),'size_bytes':end-start+1,'type':{'type':'bytes'},'role':name+'; unlisted byte roles unresolved, aliases above are intentional.','reset_scope':'boot','evidence':ev('$39B1',status='disassembled')})
    doc['ram_map']=sorted(ram,key=lambda r:(int(r['address'][1:],16),r['id']))
    subs=[]
    for id,addr,description in [('credit_meter',0x01ff,'Debounce coins and service credit, meter queue.'),('publish_scroll_sprites',0x0205,'Publish scroll and six visible sprites.'),('integrate_actors',0x02eb,'Integrate all nine actor records, perpendicular player correction.'),('smoke',0x02ee,'Place pending patches and debit activation fuel.'),('fuel',0x02f1,'Drain fuel while active side gate is set.'),('radar',0x02f4,'Publish radar slots and mirror under flip.'),('visible_collision',0x036d,'Grace-gated visible car collision; direct crash jump.'),('timers',0x03c3,'Advance wait, grace, prescaler, elapsed tier and fuel counters.'),('sound',0x043f,'Update sound, credit lockout and service routing.')]:
        subs.append({'id':id,'when':True,'entry_address':hx(addr),'actions':[action(id,description=description)],'evidence':ev(hx(addr))})
    for phase,addr in enumerate([0x1052,0x0cd6,0x1052,0x1774,0x1052,0x15bd]):
        subs.append({'id':f'foreground_phase_{phase}','when':predicate('foreground_phase',value=phase),'entry_address':hx(addr),'actions':[action('foreground_dispatch',phase=phase,entry=hx(addr),loop_entry='$0C2C')],'evidence':ev('$0C2C','$0C4B',notes='Foreground executes independently of VBlank; phases0,2,4 steer;1 AI;3 grid collision;5 sprite assignment; $0C65 clears phase.')})
    doc['main_loop']={'clock_domain':'arcade_refresh','cadence':time(1),'interrupt':'vblank_irq','entry_address':'$01F0','subsystems':subs,'evidence':ev('$0030','$01F0','$0C2C',notes='IM0 vector $F7 -> RST$30; IRQ acknowledge $01F9, watchdog $01FC, re-enable $0465. Foreground phases are not a fixed one-call-per-frame schedule.')}
    fields=[]
    for off,size,name,role in [(0,1,'lifecycle','0 moves; nonzero wait; smoke flag selects stun animation.'),(1,2,'velocity','Signed16 little endian 8.8 subpixel velocity.'),(3,1,'axis','0=Y,$FF=X.'),(4,2,'x_subcell','Signed16 within-cell X; crossing ±24 pixels advances cell.'),(6,2,'y_subcell','Signed16 within-cell Y.'),(8,1,'maze_x','Logical maze X.'),(9,1,'carry','Indirect carry adjustment, standalone interpretation unresolved.'),(10,1,'maze_y','Logical maze Y; $64 off-map sentinel.'),(11,1,'projection_carry','Sprite packet start; low bit ninth X.'),(12,1,'sprite_x','Projected X low.'),(13,1,'packet_gap','Publishing gap, unresolved.'),(14,1,'sprite_y','Projected Y.'),(15,1,'pose','Pose and flips.'),(16,1,'color','Sprite palette.'),(17,2,'cell_pointer','Runtime work-grid pointer.'),(19,1,'steering_wait','Steering/collision wait.'),(20,1,'turn_scratch','Turn classification scratch.'),(21,1,'smoke_stun','Smoke stun flag.'),(22,10,'unused_common','Unresolved common fields; score row aliases can occupy this span.')]:
        fields.append({'id':name,'offset_bytes':off,'size_bytes':size,'type':{'type':'signed' if name in ['velocity','x_subcell','y_subcell'] else 'bytes','byte_order':'little'},'role':role,'reset_scope':'life','evidence':ev('$00CE','$0184',status='unresolved' if 'unresolved' in role.lower() else 'disassembled')})
    doc['entities']=[{'id':id,'name':name,'max_count':n,'struct_size_bytes':32,'ram_entry_id':'bank_8000','fields':fields,'states':['moving','waiting','smoke_stunned'],'evidence':ev('$0C6C','$0AC6',notes=note)} for id,name,n,note in [('player','Player',1,'Base $8068.'),('red_car','Red car',8,'Bases $8088+i*$20, i0..7. Nine shared actors including player.')]]
    turn=[rule('buffered_steering','Read active port vector $899E, direction decode $118A-$11BD; $8049-$804B preserve buffered state; retry prior steer at $10A7. No fixed frame expiry established.','$1052','$1188',input_masks={'left':4,'right':8,'down':16,'up':32}),rule('perpendicular_centering','Axis tests select legal turn; residual correction in $805A integrated separately from main velocity; masks $8048 select per-axis movement.','$109B','$1127','$114E',cell_pixels=24)]
    camera=[rule('scroll_stream','16-bit accumulators $804C/$804E; signed residual $8050/$8051; stream strips at ±7; initial32x32 window. Physical tilemap wraps, logical maze bounds do not.','$11BF','$1314',strip_threshold=7)]
    speed_rules=[rule('speed_record_'+str(r['index']),'Four little-endian unsigned magnitudes; 256 subpixels/pixel. Runtime sign and axis selected separately.',r['start_address'],**r) for r in t['speed_records']]
    doc['movement_and_physics']={'subpixels_per_pixel':256,'speeds':[], 'frame_step_tables':[], 'turning':{'buffer_duration':None,'alignment_tolerance':None,'rules':turn,'evidence':ev('$1052','$1188',notes='Buffer duration and fixed numeric alignment tolerance unresolved; ROM algorithms are authoritative.')},'scroll_camera':{'target_actor_id':'player','bounds':rect(768,1344),'wrap_x':False,'wrap_y':False,'rules':camera,'evidence':ev('$11BF','$1314')},'collisions':[{'id':'player_collision','actor_id':'player','hitbox':dict(coord(-10,-10,'px'),w=21,h=21),'other_actor_ids':['red_car'],'blocking_tile_kinds':['wall','rock'],'checks':[rule('visible_car_overlap','ROM $038B-$03B2 compares published screen coordinates, grace $824C gates; direct jump $18C1. Grid object collision instead adjusts current cell pointer by within-cell position. The hitbox is the relative-coordinate acceptance region: abs(dx)<11 and abs(dy)<11, inclusive integer deltas -10..10. It is not a measured sprite silhouette.','$038B','$03B2','$1774','$17C2')],'evidence':ev('$036D','$03BA')}]}
    ai=[rule('red_pursuit','Choose pursuit axis from player relative position, inspect legal neighboring terrain, avoid dead ends and use scratch $81B5; centered/intersection decisions at $0D43 onward. Center gate uses (signed high subcell+3)<7 on both axes, i.e. -3..3 pixels. Compare absolute Y and X displacement; prefer the larger displacement axis, choose velocity sign toward target. Reject straight reversal, try perpendicular axis, then current direction, opposite axis and opposite sign through $0E63 terrain tests. $81B5 selects normal versus alternate speed. Opponent index masks adjust predictive target by1 or3 along player heading.','$0CD6','$0F23',centering_min=-3,centering_max=3),rule('red_car_knock','Car-to-car and rock contact changes axis/sign and imposes steering wait via $1885; rocks class3 at $1815-$1855.','$17C3','$1885'),rule('smoke_contact','Tiles $BD-$C5 trigger lifecycle $88, stun flag +$15 and steering wait $82; animation $0185-$01EB clears patch and stun.','$0D25','$0D41','$0185',lifecycle=136,steering_wait=130)]
    doc['ai_and_spawns']={'enemy_types':[{'id':'red','actor_id':'red_car','initial_state':'chase','states':{name:{'id':name,'category':category,'per_frame_actions':[action('red_'+name)],'transitions':[],'evidence':ev('$0CD6',notes=note)} for name,category,note in [('chase','chase','Pursuit/intersection rules follow.'),('stunned','stunned','Smoke lifecycle counters.'),('challenge_wait','challenging_stage','Zero speed until one fuel unit triggers final speed tier.')]},'evidence':ev('$0CD6')}],
        'counts':[{'enemy_type_id':'red','when':{'first_round':r['displayed_round'],'last_round':r['displayed_round']},'count':r['red_cars'],'evidence':ev(r['start_address'])} for r in t['round_setup_records']],
        'intersection_rules':ai,'aggression_triggers':[rule('challenge_wakeup','Forced-fixture probe: first nonzero opponent speed at remaining1, seven frames before zero; not at zero.', '$1F71','$1B1F',status='forced-fixture',measurement=p['runs']['challenging']['measurements']['exhaustion'])],
        'spawn_rules':[rule('actor_spawn','Player(15,50), up. RST$10 adjusts first five staging slots for counts1/2; $0AFA-$0B09 adjusts counts3/4; count>=6 moves later slots to y1. Lifecycle starts$88. Exact per-count coordinates provided, including off-map y100 sentinel.','$0010','$0AB5','$0BBA','$0C6C',player_x=15,player_y=50,enemy_count_max=8,positions_by_count={str(n):enemy_spawns(n) for n in range(1,9)})]}
    smoke_rules=[rule('smoke_activate','Active-low input history pattern$0C, zero pending budget, paid/nonchallenge and enough coarse fuel; debit2 coarse units=20 steps; coarse0,1,2 rejects without committing. Grant3 pending patch attempts.','$0F67','$0FA5',fuel_steps=20,pending_attempts=3),rule('smoke_place','Eligible $81 road with attr7; behind player pose; consume attempt and request smoke sound. Contact animation clears 3x3 patch. Maximum visible patches and unhit lifetime unresolved.','$0FAA','$1009','$0185',tiles_first=189,tiles_last=197),ai[2]]
    doc['items_and_hazards']={'flags':[{'kind':kind,'multiplier':2 if kind=='special' else 1,'collect_actions':[action('collect_'+kind,ordinal_points=100,special_before_own_award=kind=='special',lucky_tally_restore=kind=='lucky')],'evidence':ev('$19A1','$1AC5',notes='100*life ordinal, doubled after special including special itself. Lucky nonfinal fuel tally restores saved fuel; tenth flag uses round-clear tally only.')} for kind in ['normal','special','lucky']],
        'rocks':{'max_active':12,'collision_rules':[ai[1]],'spawn_rules':[rule('rock_prng_selection','Select map tail $E0+(PRNG low&$1E); preserve duplicate candidate pairs; round record byte3 count.','$1343','$1376',candidate_tables=t['rocks'])],'evidence':ev('$1343','$1376')},
        'smokescreen':{'fuel_cost':20,'max_active':3,'lifetime':None,'stun_duration':None,'rules':smoke_rules,'evidence':ev('$0F67','$1009',notes='max_active is pending budget only, not a proven bound on visible patches; lifetime/stun elapsed frames unmeasured.') }}
    fuel_rules=[rule('empty_slowdown','Zero latches $8292, inhibits further tier changes; subtract$20 target speed each64 prescaler ticks to record floor, player smooths toward target.','$0482','$049B','$1F6D',step=32,period_frames=64),rule('fuel_conversion_tiers','Score step=10 points; partial final groups still award because caller completes group after fuel reaches zero. VBlank waits in each tally branch.','$1FA9','$2061',tiers=[{'first_round':1,'last_round':3,'fuel_step':3,'points':10},{'first_round':4,'last_round':7,'fuel_step':2,'points':10},{'first_round':8,'last_round':11,'fuel_step':3,'points':20},{'first_round':12,'last_round':None,'fuel_step':2,'points':20}])]
    bonuses=[rule('flag_generation','PRNG road rejection and strict proximity limits; fixed anchors(15,0),(15,50); normal8/lucky1/special1. Restore per-side uncollected cells after death.','$1379','$140A',exclusion_anchors=t['exclusion_anchors']),rule('life_flag_reset','Ordinal$8250 and special$8023 clear each life; round collection per side persists; collected special does not retain doubling after death.','$0C71','$0C80'),rule('lucky_fuel','Nonfinal lucky converts remaining fuel then restores saved pair, elapsed/tier/empty state; final lucky defers to normal clear.','$1E62','$1EA7',measurement=p['runs']['clear_and_lucky']['measurements']['tally_checkpoints'],status='forced-fixture'),rule('bonus_matrix','Exact ROM pointer matrices, encoded score rows and dynamic service/paid matrix. Award only first equality per-side threshold flag $81B2.','$2485','$2504','$208F',tables=t['bonus_life_thresholds'],dynamic_matrix=p['dip_matrix'])]
    thresholds=[]
    for row in p['dip_matrix']:
        for score in row['paid_bonus_thresholds']:
            if score is not None:
                thresholds.append({'dip_id':'bonus','dip_value':f'${row["difficulty_mask"]|row["bonus_mask"]:02X}','points':score,'evidence':ev('$0541','$0563',status='forced-fixture',notes=f'Paid decode difficulty_mask={row["difficulty_mask"]}, bonus_mask={row["bonus_mask"]}; starting lives={row["paid_starting_lives"]}.')})
    doc['fuel_and_scoring']={'fuel':{'initial':600,'initial_by_round':[],'drain_rates':[{'amount':1,'period':time(r['fuel_divider']),'when':predicate('round_parameter_record',displayed_round=r['displayed_round'],active_fuel_gate=True),'evidence':ev(r['start_address'],'$1ECC')} for r in t['round_setup_records']], 'low_threshold':100,'empty_penalty':fuel_rules,'round_clear_conversion':None,'evidence':ev('$08FC','$0901','$1ECC','$1F2B',notes='Fuel value=units+10*coarse; initial(0,$3C). Low text coarse<10; natural warning at100. Conversion tiers in empty_penalty/fuel_conversion_tiers because schema provides only one dedicated conversion record.')},'bonuses':bonuses,'extra_life_thresholds':thresholds,'score_format':{'digits':6,'encoding':'decimal_digits','overflow':'custom','evidence':ev('$210F','$2129',notes='Rotating8-byte tile-coded score row, with blanks and decimal digit codes. Ten-point increment operation, carry order from+2; overflow beyond row follows original routine.')}}
    progression=[rule('round_record_'+str(r['displayed_round']),'Exact eight-byte round parameter record.',r['start_address'],**r) for r in t['round_setup_records']]+speed_rules
    progression += [rule('round_parameter_wrap','At displayed20 select round16 record; then repeat16..19 independently of16-round maze cycle.','$1B42','$1B53'),rule('side_pointer_vectors','Copy12 little-endian vectors from $2163 P1 or$217B P2 into$8988-$899F; upright P2 keeps P1 input.','$1933','$195D',vectors=pointer_vectors()),rule('unresolved_coordinate_tables','Only boot checksum reader$3975 observed; zero post-boot reads in recorded normal runs, no claim about all possible executions.','$3500','$357F',status='unresolved',blocks=t['unresolved_coordinate_blocks'])]
    doc['round_progression']={'round_sequence':[{'when':{'first_round':r,'last_round':r},'stage_kind':'challenging' if r%4==3 else 'normal','maze_id':'maze_'+str((r//4)&3),'rules':[],'evidence':ev('$1B24')} for r in range(1,17)],'challenging_stage_cadence':{'first_round':3,'repeat_every':4,'when':predicate('internal_round_and_3_zero'),'evidence':ev('$09CA','$0A90')},'difficulty_scaling':[{'when':{'first_round':1},'parameters':{'rule_index':r['id']},'evidence':r['evidence']} for r in progression], 'two_player':{'switch_when':predicate('life_lost_or_side_finished'),'persistent_variables':['lives','round','collected_flags','fuel','score','flag_lists','rock_lists','elapsed','fuel_gate'],'restore_actions':[action('switch_side',pointer_vectors=pointer_vectors(),rules=progression)],'evidence':ev('$18E8','$195F','$1CFC',notes='Alternate only when side mask permits; skip exhausted side, restore active pointer set and cabinet flip. Full round/speed table actions embedded here are schema Scalar operation arguments.')}}
    arcade={'table_size':1,'default_entries':[{'score':20000}],'qualification':predicate('score_exceeds_shared_record'),'tie_rule':'prefer_existing','initials_entry':None,'storage':'volatile','rules':[rule('shared_record','Single shared row$8060-$8067 seeded20000. Compare/copy$2064-$208C; $82D0 reached latch; after game over display new-record celebration and cue. No arcade initials/leaderboard writer.','$0538','$2064','$208C','$1CBE',measurement=p['runs']['new_record']['measurements']['high_score'],status='forced-fixture')],'evidence':ev('$2064',notes='RAM record$8060-$8067; one shared record only.')}
    extension={'table_size':10,'default_entries':[],'qualification':predicate('score_exceeds_last_or_table_not_full'),'tie_rule':'prefer_existing','initials_entry':{'length':3,'characters':'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ','timeout':None,'evidence':ev(status='port-extension',notes='Proposed CoCo3 initials alphabet and length; no arcade equivalent.')},'storage':'host_file','rules':[rule('coco_score_contract','Proposed CoCo3 extension:10 descending entries,3 initials, stable existing-first ties, nonnegative decimal score; transactional versioned JSON save; invalid save ->empty table; insert once at completed player game, not per life; shared arcade record remains separate.',status='port-extension',capacity=10,version=1)] ,'evidence':ev(status='port-extension',notes='Concrete proposed target contract, not extracted arcade behavior.')}
    extension['rules'][0]['evidence'].pop('rom_addresses',None)
    # Put complete ROM records in native Rule arrays, not inside a side-switch
    # Action's scalar argument map. All nineteen parameter and twenty-one speed
    # records retain their own evidence and addresses.
    doc['round_progression']['round_sequence'][0]['rules'] = progression
    doc['round_progression']['two_player']['restore_actions'] = [action('switch_side', pointer_vectors=pointer_vectors())]
    doc['fuel_and_scoring']['fuel']['empty_penalty'] = [dict(r['actions'][0], when=r['when'], evidence=r['evidence']) for r in fuel_rules]
    doc['high_score_management']={'arcade':arcade,'coco_port_extension':extension}
    return doc


def pointer_vectors():
    rom=(ROOT/'build/nrallyx-re/rom-linear.bin').read_bytes()
    names=['lives','round','collected_flags','fuel','score','flag_pointers','flag_xy','rocks','hud_indicator','elapsed','fuel_gate','input_port']
    return {side:{name:hx(int.from_bytes(rom[base+2*i:base+2*i+2],'little')) for i,name in enumerate(names)} for side,base in [('p1',0x2163),('p2',0x217b)]}


def enemy_spawns(count):
    """Final slot coordinates from $0AB5-$0BBA, including RST $10 helper."""
    positions=[[13,52],[15,52],[17,52],[19,52],[21,52],
               [15,100],[17,100],[13,100]]
    if count < 3:
        positions[2][1]=100
    if count == 1:
        positions[1][1]=100
        positions[0][0]=15
    if count <= 3:
        positions[3][1]=100
    if count <= 4:
        positions[4][1]=100
    else:
        positions[4][0]=11
    for index in range(5,min(count,8)):
        positions[index][1]=1
    return positions


def audio(t, manifest):
    mapping={
        'coin':([0],[1],['$1766','$1769']), 'service_credit':([1],[1],['$16F6','$16FE']),
        'engine_tone':([2],[1],['$1066','$1069']), 'flag':([3],[1],['$19AC','$19C2']),
        'special_flag':([4],[1],['$19B7','$19C2']), 'smoke':([5],[1],['$1006','$1009']),
        'low_fuel':([6],[1],['$0F5C','$1F0B','$1F10']), 'extra_life':([7],[3],['$20BC','$20BF']),
        'round_clear':([8,9,10],[1,2,3],['$1AEF','$1AF4']), 'fuel_tally_tick':([11],[1],['$1FBB','$1FC2']),
        'normal_bgm':([16,17,13,14],[2,3],['$0C17','$0C1A']), 'challenging_bgm':([13,23,14],[2,3],['$0C17','$0C1A']),
        'challenge_intro':([15],[1],['$09D3','$09D6']), 'bang_crash':([] ,[],['$18CB','$18D1','$1BB4','$1BBA']),
        'start_jingle':([18,19,20],[1,2,3],['$0869','$086B']), 'new_record':([21,22],[1,2],['$1C91','$1C94'])}
    cues=[]
    streams=t['audio_tables']['cue_pointer_table']['cues']
    for name,m in manifest['cues'].items():
        ids,voices,callers=mapping[name]
        trace='build/nrallyx-re/traces/audio/'+name+'/frames.tsv.gz'
        assert (ROOT/trace).is_file(),trace
        meta=read(m['metadata']['path'])
        for ref in [m['metadata']]+meta['artifacts']:
            assert asset(ref['path'])['sha256']==ref['sha256'],ref['path']
        notes={'rom_streams':[streams[i] for i in ids], 'rom_voice_sequence':voices,'measurement':m,'trace_artifacts':meta['artifacts'],
               'driver':'RST$08->$2580; ordered shadow writes arbitrate; note low nibble frequency index, upper nibble right shift; duration byte tick count; $FF ends.',
               'limitations':manifest['limitations']}
        stream_voices = ([2,3,2,3] if name=='normal_bgm' else
                         [2,3,3] if name=='challenging_bgm' else voices)
        notes['stream_voice_bindings'] = [{'cue_id': i, 'voice': v,
            'pointer': streams[i]['stream_start_address']} for i,v in zip(ids,stream_voices)]
        notes['timing_definition'] = ('duration_frames is measured inclusive WSG active span; null for ongoing music or unmeasured sample. '
            'loop_frame is measured loop period in arcade frames, rather than an absolute probe timestamp. '
            'Stream raw duration sum can differ from measured span because of arbiter ordering, latches and tails.')
        if name=='engine_tone': notes['special']='Only first dynamic entries at indices0/2 are selected; full linear decoded stream duration is not actual engine duration.'
        if name=='extra_life': notes['special']='Melody voice3; $27C1 additionally sets voice1 volume, observed49 frames versus voice3 48.'
        if name=='bang_crash': notes['special']='128 falling edges at$A180, sample playback length not measured.'
        loop=m['loop']
        cues.append({'id':name,'name':name.replace('_',' '),'category':'sample' if name=='bang_crash' else 'music' if name.endswith('bgm') else 'jingle' if name in ['start_jingle','new_record','challenge_intro','round_clear'] else 'sfx',
            'rom_address':streams[ids[0]]['stream_start_address'] if ids else None,'caller_addresses':callers,
            'channels_used':['bang'] if not ids else ['wsg_voice_'+str(v) for v in sorted(set(voices+([1] if name=='extra_life' else [])))],
            'loops':bool(loop),'loop_frame':loop['loop_period_frames'][0] if loop else None,'duration_frames':m['wsg_span_frames'],'priority':0,'demo_sound_gated':False,'trace_path':trace,
            'evidence':ev(*callers,status='forced-fixture',notes=json.dumps(notes,sort_keys=True))})
    priorities=[{'when':True,'actions':[action('source_driver_tables',tables=t['audio_tables'])],'evidence':ev('$2580','$2AFC',notes='RST$08->$2580; ordered writes, not numeric cue priority. priority0 in cue records means no total numeric priority established. Demo gating not established as a global sound DIP; observed attract plays sound.')},
        {'when':True,'actions':[action('shadow_lifecycle',requests='$89F4-$89F6',latches='$8A08-$8A16',timers='$8A28-$8A3F',indices='$8A48-$8A5F',defaults='$8A68-$8A7F',frequency='$8B88-$8B93',volume='$8B94-$8B96',waveform='$8B97-$8B99',pointer_vectors='$8B9A/$8B9C/$8B9E',cue_id='$8BA8',completion='$8BA9',tally_gate='$8BAC/$8BAD',initialized='$8BAE',music_phase='$8BAF')],'evidence':ev('$2B17','$2A02','$2A52',notes='One-time24 defaults, clear volume each tick, select channel pointers, interpret streams, commit low nibbles $29BC-$29FE. $89F5 bit0 idle used by foreground waits.')}]
    allocations=[{'source_channel_ids':['wsg_voice_'+str(i+1)],'target':'tone_'+str(i),'priority':i,'when':True,'notes':'Preserve source voice arbitration, then map frequency to nearest valid SN76489 divider.','evidence':ev(status='port-extension')} for i in range(3)]
    allocations.append({'source_channel_ids':['bang'],'target':'noise','priority':100,'when':True,'notes':'Crash noise envelope on independent fourth channel; use fixed noise clocks to avoid stealing tone2.','evidence':ev(status='port-extension')})
    return {'schema':'arcade-extraction-v1','sound_driver':{'update_rate':refresh(),'update_interval':time(1),
        'ram_channels':[{'id':'wsg_voice_'+str(i+1),'kind':'wsg_voice','hardware_channel_id':'namco_wsg','ram_addresses':[hx(0x8b88+4*i+j) for j in range(4)]+[hx(0x8b94+i),hx(0x8b97+i)],'evidence':ev('$2A02','$29BC')} for i in range(3)],
        'command_queue':None,'priority_rules':priorities,'discrete_and_sample_hardware':[{'channel_id':'bang','hardware_id':'bang','kind':'sample','trigger':predicate('falling_edge',address='$A180',mask=1),'evidence':ev('$28AB','$28BF',status='forced-fixture',notes='128 falling edges measured; no WSG crash stream; length unresolved.')}],'evidence':ev('$2580','$044B','$382C',notes='Both normal and service ISR sound updates. Requests are bit latches plus coin counters, not a FIFO command queue.')},
        'waveforms':asset('assets/arcade/waveforms.json'),'cues':cues,
        'coco_gmc_mapping_hints':{'target_chip':'SN76489','allocation_mode':'multiple_voices','voice_allocations':allocations,
            'arbitration_rules':[{'when':True,'actions':[action('sn76489_map',formula='divider=clamp(round(target_clock_hz/(32*source_hz)),1,1023)',wsg_formula='source_hz=96000*20bit_frequency/(2**20)',volume='Quantize source 0..15 amplitude to nearest logarithmic attenuation;0 -> mute15',scheduling='Accumulate rational arcade time against CoCo frame clock; preserve cue and loop timing',priority='Execute original ordered WSG arbitration first; tone0 SFX may replace engine; music retains tone1/2; crash uses noise',waveforms='Select tone or noise approximation by PROM harmonic content; exact32-sample waveforms unavailable on PSG')],'evidence':ev(status='port-extension')}],
            'notes':'Proposed GMC4-channel allocation:3 tone+1 noise. Supply actual GMC oscillator clock; no unverified clock constant. Never silently drop extra-life voice3 melody or concurrent voice1 side effect.', 'evidence':ev(status='port-extension')}}


def validate(documents):
    from jsonschema import Draft7Validator
    schemas=[read('schemas/'+name+'.schema.json') for name in ('common',)+ROLES]
    try:
        from referencing import Registry, Resource
        registry=Registry().with_resources((s['$id'],Resource.from_contents(s)) for s in schemas)
        def validator(schema):
            return Draft7Validator(schema, registry=registry)
    except ImportError:
        from jsonschema import RefResolver
        store={s['$id']:s for s in schemas}
        def validator(schema):
            return Draft7Validator(schema, resolver=RefResolver.from_schema(schema,store=store))
    errors=[]
    for role,schema in zip(ROLES,schemas[1:]):
        Draft7Validator.check_schema(schema)
        failures=list(validator(schema).iter_errors(documents[role]))
        errors.extend(f'{role}:{list(e.absolute_path)}: {e.message}' for e in failures)
        print(f'{role}: {len(failures)} schema errors; {(ROOT/"spec"/(role+".json")).stat().st_size if (ROOT/"spec"/(role+".json")).exists() else 0} bytes')
    if errors:
        raise ValueError('\n'.join(errors))
    # Do not rely on a validator's incidental address parser implementation.
    def walk(value):
        if isinstance(value,dict):
            yield value
            for v in value.values():yield from walk(v)
        elif isinstance(value,list):
            for v in value:yield from walk(v)
    maze_ids={m['id'] for m in documents['mazes']['mazes']}
    for doc in documents.values():
        for node in walk(doc):
            for addr in node.get('rom_addresses',[]):assert 0<=int(addr.replace('$','0x'),16)<=0x3fff,addr
            for addr in node.get('ram_addresses',[]):assert any(a<=int(addr.replace('$','0x'),16)<=b for a,b in [(0x8000,0x8fff),(0x9800,0x9fff)]),addr
            if 'maze_id' in node:assert node['maze_id'] in maze_ids
            if 'path' in node:
                assert (ROOT/node['path']).is_file(),node['path']
                if 'sha256' in node:assert asset(node['path'])['sha256']==node['sha256']
            if node.get('trace_path'):assert (ROOT/node['trace_path']).is_file()
    assert len(documents['audio']['cues'])==16
    assert sum(len(m['rocks']['candidates']) for m in documents['mazes']['mazes'])==64
    # Exercise the repository validator's cross-reference/index checks against
    # exactly this owned subset, without reading or writing other specs.
    validator_api = runpy.run_path(str(ROOT/'scripts/validate_extraction.py'))
    subset = validator_api['ExtractionValidator'](ROOT/'spec', ROOT/'schemas')
    subset.documents = documents
    subset.manifest = {}
    subset.json_files = {ROOT/'spec'/(role+'.json'):doc for role,doc in documents.items()}
    subset.check_references()
    subset.check_addresses()
    if subset.errors:
        raise ValueError(json.dumps(subset.errors,indent=2))
    print('Repository validator subset: zero cross-reference/index/address errors.')
    print('Core semantic checks: zero errors (ROM/RAM addresses, maze references, asset hashes, trace paths,64 rock candidates,16 cues).')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if args.check:
        documents={role:read('spec/'+role+'.json') for role in ROLES}
    else:
        t=read('build/nrallyx-re/rom-tables.json');p=read('build/nrallyx-re/dynamic-probe-report.json')
        assert len(t['round_setup_records'])==19 and len(t['speed_records'])==21
        rom=(ROOT/'build/nrallyx-re/rom-linear.bin').read_bytes()
        assert hashlib.sha256(rom).hexdigest()==read('assets/arcade/rom-manifest.json')['program_rom']['sha256']
        for record in t['round_setup_records']+t['speed_records']:
            start=int(record['start_address'][1:],16)
            assert rom[start:start+8]==bytes.fromhex(record['raw_hex']),record['start_address']
        for maze in t['mazes']:
            base=int(maze['page_base'][1:],16)
            decoded=[''.join('#' if rom[base+4*y+(x>>3)]&(0x80>>(x&7)) else '.' for x in range(32)) for y in range(56)]
            assert decoded==maze['rows'],maze['page_base']
        for table in t['rocks']['candidate_tables']:
            base=int(table['start_address'][1:],16)
            assert bytes(v for c in table['candidates'] for v in [c['x'],c['y']])==rom[base:base+32]
        for stream in t['audio_tables']['cue_pointer_table']['cues']:
            pointer=int(stream['pointer_address'][1:],16)
            assert int.from_bytes(rom[pointer:pointer+2],'little')==int(stream['pointer'],16)
        tile_ids={tile['index'] for tile in read('assets/arcade/tiles.json')['tiles']}
        for recipe in t['lookup_tables']['object_road_3x3_tile_recipes']['recipes']:
            assert all(int(b,16) in tile_ids for b in recipe['tile_bytes_row_major'])
        documents={'hardware':hardware(t),'mazes':mazes(t,p),'mechanics':mechanics(t,p),'audio':audio(t,read('assets/arcade/audio/audio-manifest.json'))}
        for role,doc in documents.items():
            (ROOT/'spec').mkdir(exist_ok=True)
            (ROOT/'spec'/(role+'.json')).write_bytes((json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode('utf-8'))
    validate(documents)


if __name__=='__main__':
    main()
