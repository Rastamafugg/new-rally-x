"""Generate original compact glyphs and native bitmap menu records.

Only text metadata is read from the specification. No arcade graphics or
music are reconstructed. All framebuffer addresses use 128 bytes per line.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Original five-column, seven-row lettering in an eight-pixel cell.
FONT = {
 ' ':['00000']*7,
 'A':['01110','10001','10001','11111','10001','10001','10001'],
 'B':['11110','10001','10001','11110','10001','10001','11110'],
 'C':['01111','10000','10000','10000','10000','10000','01111'],
 'D':['11110','10001','10001','10001','10001','10001','11110'],
 'E':['11111','10000','10000','11110','10000','10000','11111'],
 'F':['11111','10000','10000','11110','10000','10000','10000'],
 'G':['01111','10000','10000','10111','10001','10001','01110'],
 'H':['10001','10001','10001','11111','10001','10001','10001'],
 'I':['11111','00100','00100','00100','00100','00100','11111'],
 'J':['00111','00010','00010','00010','10010','10010','01100'],
 'K':['10001','10010','10100','11000','10100','10010','10001'],
 'L':['10000','10000','10000','10000','10000','10000','11111'],
 'M':['10001','11011','10101','10101','10001','10001','10001'],
 'N':['10001','11001','10101','10011','10001','10001','10001'],
 'O':['01110','10001','10001','10001','10001','10001','01110'],
 'P':['11110','10001','10001','11110','10000','10000','10000'],
 'Q':['01110','10001','10001','10001','10101','10010','01101'],
 'R':['11110','10001','10001','11110','10100','10010','10001'],
 'S':['01111','10000','10000','01110','00001','00001','11110'],
 'T':['11111','00100','00100','00100','00100','00100','00100'],
 'U':['10001','10001','10001','10001','10001','10001','01110'],
 'V':['10001','10001','10001','10001','10001','01010','00100'],
 'W':['10001','10001','10001','10101','10101','11011','10001'],
 'X':['10001','10001','01010','00100','01010','10001','10001'],
 'Y':['10001','10001','01010','00100','00100','00100','00100'],
 'Z':['11111','00001','00010','00100','01000','10000','11111'],
 '0':['01110','10001','10011','10101','11001','10001','01110'],
 '1':['00100','01100','00100','00100','00100','00100','01110'],
 '2':['01110','10001','00001','00010','00100','01000','11111'],
 '3':['11110','00001','00001','01110','00001','00001','11110'],
 '4':['00010','00110','01010','10010','11111','00010','00010'],
 '5':['11111','10000','10000','11110','00001','00001','11110'],
 '6':['01110','10000','10000','11110','10001','10001','01110'],
 '7':['11111','00001','00010','00100','01000','01000','01000'],
 '8':['01110','10001','10001','01110','10001','10001','01110'],
 '9':['01110','10001','10001','01111','00001','00001','01110'],
 '-':['00000','00000','00000','11111','00000','00000','00000'],
 '/':['00001','00010','00010','00100','01000','01000','10000'],
}
CHARS = ' 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-/'

def generate(work):
    options = json.loads((ROOT/'spec/options-debug.json').read_text())
    schedule = next(x for x in options['coco_port_options']['options']
                    if x['id'] == 'bonus_life_schedule') if isinstance(options['coco_port_options'], dict) else None
    # Fail on specification drift rather than silently changing the menu contract.
    if schedule is not None:
        assert len(schedule['choices']) == 4
    glyphs = b''.join(bytes([int(row, 2) << 2 for row in FONT[c]] + [0]) for c in CHARS)
    (work/'presentation-font.bin').write_bytes(glyphs)
    strings = {}
    def text(s):
        if s not in strings: strings[s] = f'pres_s{len(strings)}'
        return strings[s]
    tables=[]
    def values(name, words):
        tables.append(name+'\n        fdb '+','.join(text(x) for x in words))
        return name
    values('pres_themes',['DARK','LIGHT'])
    values('pres_life_values',['3','4'])
    values('pres_bonus_values',['OFF','20K / 80K','20K / 100K','20K / 120K'])
    values('pres_bonus_four',['OFF','20K','40K','60K'])
    values('pres_round_values',[str(i) for i in range(1,20)])
    values('pres_controls',['KEYBOARD','JOYSTICK'])
    values('pres_joy_controls',['UP AXIS','DOWN AXIS','LEFT AXIS','RIGHT AXIS','SMOKE FIRE'])
    values('pres_sources',['GMC','PB1','DAC','ORCH-90','OFF','AY','SSC'])
    values('pres_waves',['TRIANGLE','SQUARE'])
    values('pres_octaves',['NORMAL','-1 OCTAVE'])
    values('pres_mixes',['BALANCED','MUSIC','SFX'])
    # label, settings byte, value table, value count, action (0=setting).
    row=lambda s, act: (s,'0','0',0,act)
    setting=lambda s,p,v,n: (s,p,v,n,0)
    screens=[
      ('NEW RALLY-X',[row('PLAY',1),row('OPTIONS',3),row('CONTROLS',4),row('HIGH SCORES',5),row('ATTRACT',2)]),
      ('OPTIONS',[setting('HUD THEME','pres_theme','pres_themes',2),setting('LIVES','pres_lives','pres_life_values',2),setting('BONUS LIFE','pres_bonus','pres_bonus_values',4),setting('START ROUND','pres_round','pres_round_values',19),setting('CONTROL','pres_control','pres_controls',2),row('SOUND',6),row('BACK',7)]),
      ('SOUND',[('SOURCE','aud_source','pres_sources',7,8),setting('WAVEFORM','aud_wave','pres_waves',2),setting('OCTAVE','aud_octave','pres_octaves',2),setting('MIX','aud_mix','pres_mixes',3),row('BACK',7)]),
      ('CONTROLS',[row('UP W / ARROW',9),row('DOWN S / ARROW',9),row('LEFT A / ARROW',9),row('RIGHT D / ARROW',9),row('SMOKE SPACE / FIRE',9),row('BACK',7)]),
      ('HIGH SCORES',[row('1',10),row('2',10),row('3',10),row('4',10),row('5',10),row('BACK',7)]),
      ('GAME OVER',[row('FINAL SCORE',11),row('HIGH SCORES',5),row('BACK',7)]),
    ]
    lines=['pres_screens','        fdb '+','.join(f'pres_screen{i}' for i in range(len(screens)))]
    for i,(title,rows) in enumerate(screens):
        lines += [f'pres_screen{i}',f'        fdb {text(title)}',f'        fcb {len(rows)}']
        for label,p,v,n,act in rows:
            lines += [f'        fdb {text(label)},{p},{v}',f'        fcb {n},{act}']
    lines += tables
    for name,s in [('pres_help','ARROWS SELECT  ESC BACK'),('pres_disabled','DISABLED'),('pres_native','NATIVE'),('pres_onebit','1-BIT'),('pres_record_text','NEW RECORD')]:
        lines += [f'{name} equ {text(s)}']
    for s,name in strings.items():
        lines += [name,'        fcb '+','.join(str(CHARS.index(c)+1) for c in s)+',0']
    (work/'presentation-data.inc').write_text('\n'.join(lines)+'\n')
    return {'font_bytes':len(glyphs),'screen_count':len(screens),'score_entries':5}
