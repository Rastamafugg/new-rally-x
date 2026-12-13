#!/usr/bin/env python3
"""Run New Rally-X behavioral probes under MAME 0.220 in WSL.

From Windows: python scripts/run_nrallyx_probes.py
From WSL: python3 scripts/run_nrallyx_probes.py
The WSL Python environment needs Pillow for PNG verification.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build/nrallyx-re'
SCREENS = ROOT / 'assets/arcade/screens'
AUDIO = ROOT / 'assets/arcade/audio'
LUA = ROOT / 'scripts/probe_nrallyx_arcade.lua'
FRAME_HZ = 60.6060606060606

SCREENS_BY_SCENARIO = {
    'attract': 'boot-check attract-title attract-demo-start attract-demo-active attract-demo-crash',
    'credit': 'credit-push-start',
    'play': 'round1-start round1-gameplay round1-smoke round1-flag-collected round1-crash game-over',
    'clear_and_lucky': 'lucky-flag-tally round-clear-tally round2-start',
    'challenging': 'challenging-stage-intro challenging-stage-active challenging-stage-exhausted',
    'new_record': 'new-record',
    'service': 'service-mode service-staff-credit',
}
CUES = {
    'normal_bgm': 6200, 'challenging_bgm': 6200, 'start_jingle': 1500,
    'challenge_intro': 1900, 'round_clear': 1500, 'new_record': 2000,
    'coin': 1100, 'service_credit': 1100, 'flag': 1100, 'special_flag': 1100,
    'smoke': 1100, 'low_fuel': 1200, 'extra_life': 1250, 'fuel_tally_tick': 1100,
    'engine_tone': 1150, 'bang_crash': 1150,
}


@dataclass(frozen=True)
class Run:
    name: str
    scenario: str
    frames: int
    difficulty: int = 0
    bonus: int = 2
    cue: str = ''


def jobs():
    yield Run('attract', 'attract', 8000)
    yield Run('play', 'play', 4500)
    yield Run('challenging', 'challenging', 3500)
    yield Run('new_record', 'new_record', 4800, bonus=0)
    yield Run('clear_and_lucky', 'clear_and_lucky', 2600)
    yield Run('ordinary_exhaustion', 'ordinary_exhaustion', 3000)
    yield Run('credit', 'credit', 1050)
    yield Run('service', 'service', 1150)
    yield Run('dip/service', 'dip_service', 1120)
    for rank in range(0, 0x40, 8):
        for award in range(0, 8, 2):
            yield Run(f'dip/paid-{rank:02x}-{award:02x}', 'dip_paid', 1260, rank, award)
    for cue, frames in CUES.items():
        yield Run(f'audio/{cue}', 'audio_cues', frames, cue=cue)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    destination = path.with_suffix(path.suffix + '.tmp')
    destination.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    destination.replace(path)


def fingerprint(path):
    with path.open('rb') as source:
        digest = sha256()
        for chunk in iter(lambda: source.read(128 * 1024), b''):
            digest.update(chunk)
    return {'path': path.relative_to(ROOT).as_posix(), 'sha256': digest.hexdigest(),
            'bytes': path.stat().st_size}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tables(path, completed_frames):
    with gzip.open(path, 'rt', encoding='ascii', newline='') as stream:
        reader = csv.DictReader(stream, delimiter='\t')
        rows = list(reader)
    require(rows and all(None not in row and None not in row.values() for row in rows),
            f'{path}: invalid TSV row width')
    frames = [int(row['frame']) for row in rows]
    if path.name == 'frames.tsv.gz':
        require(frames == list(range(1, completed_frames + 1)), f'{path}: missing frame rows')
    else:
        require(reader.fieldnames == ['frame', 'kind', 'value', 'detail']
                and rows[-1]['kind'] == 'done' and int(rows[-1]['value']) == completed_frames
                and frames == sorted(frames) and frames[0] >= 1 and frames[-1] == completed_frames,
                f'{path}: truncated or invalid event stream')
    return rows


def compress_tsv(source, directory, completed_frames):
    target = directory / (source.name + '.gz')
    with source.open('rb') as plain, target.open('wb') as output:
        with gzip.GzipFile(filename='', fileobj=output, mode='wb', mtime=0) as compressed:
            shutil.copyfileobj(plain, compressed)
    return tables(target, completed_frames), fingerprint(target)


def verify_png(source):
    from PIL import Image

    with Image.open(source) as png:
        require(png.format == 'PNG', f'{source}: expected PNG')
        png.verify()
    with Image.open(source) as png:
        require(png.size == (288, 224), f'{source}: unexpected viewport size {png.size}')
        rgb = png.convert('RGB')
        histogram = rgb.getcolors(rgb.width * rgb.height)
        require(len(histogram) >= 2 and max(count for count, _ in histogram) < rgb.width * rgb.height - 24,
                f'{source}: blank or near-blank image')
        return {'width': rgb.width, 'height': rgb.height, 'colors': len(histogram),
                'pixel_sha256': sha256(rgb.tobytes()).hexdigest()}


def launch(run, stage, args):
    here = stage / run.name
    here.mkdir(parents=True)
    env = {
        **os.environ,
        'SDL_VIDEODRIVER': 'dummy',
        'SDL_AUDIODRIVER': 'dummy',
        'NRALLYX_SCENARIO': run.scenario,
        'NRALLYX_PROBE_OUT': str(here),
        'NRALLYX_FRAMES': str(run.frames),
        'NRALLYX_DIFFICULTY': str(run.difficulty),
        'NRALLYX_BONUS': str(run.bonus),
        'NRALLYX_CUE': run.cue,
    }
    command = [
        args.mame, 'nrallyx', '-rompath', args.rompath, '-video', 'none', '-sound', 'none',
        '-nothrottle', '-frameskip', '0', '-noreadconfig', '-debug', '-debugger', 'none',
        '-skip_gameinfo', '-cfg_directory', str(here / 'cfg'), '-autoboot_delay', '0',
        '-autoboot_script', str(LUA), '-seconds_to_run', str(run.frames // 60 + 10),
    ]
    result = subprocess.run(command, env=env, cwd=here, capture_output=True,
                            text=True, timeout=120, check=False)
    log = result.stdout + result.stderr
    require(result.returncode == 0 and '[LUA ERROR]' not in log,
            f'{run.name}: MAME probe failed\n{log}')
    require((here / 'events.tsv').is_file() and (here / 'frames.tsv').is_file(),
            f'{run.name}: probe output missing\n{log}')
    return run, here


def pc_events(events, address):
    return [row for row in events if row['kind'] == 'pc' and row['value'] == address]


def pc_frames(events, address):
    return sorted({int(row['frame']) for row in pc_events(events, address)})


def changes(rows, *keys):
    previous = None
    timeline = []
    for row in rows:
        state = tuple(int(row[key]) for key in keys)
        if state != previous:
            timeline.append(dict(frame=int(row['frame']), **dict(zip(keys, state))))
            previous = state
    return timeline


def first_row(rows, predicate, description):
    row = next((row for row in rows if predicate(row)), None)
    require(row is not None, f'missing witness for {description}')
    return row


def observation(row, *keys):
    return {'frame': int(row['frame']), **{key: int(row[key]) for key in keys}}


def fuel_state(row):
    state = observation(row, 'mode', 'round', 'fuel_units', 'fuel_tens', 'fuel_divider', 'fuel_divisor',
                        'tier', 'elapsed', 'empty', 'opponent_speed', 'alternate_speed', 'target_speed')
    state['remaining_units'] = 10 * state['fuel_tens'] + state['fuel_units']
    state['actor_velocities'] = row['actor_velocities']
    return state


def fuel_measurements(rows, events):
    fixture = int(next(row['frame'] for row in events
                       if row['kind'] == 'fixture' and row['value'] == 'fuel_pair'))
    empty = next(frame for frame in pc_frames(events, '1F6D') if frame > fixture)
    almost_empty = next(frame for frame in pc_frames(events, '1F71') if frame > fixture)
    window = rows[fixture - 1:empty + 1]
    wake = first_row(window, lambda row: row['tier'] == '1' and int(row['elapsed']) >= 200,
                     'highest-speed tier at exhaustion')
    empty_play = []
    for row in rows[empty - 1:]:
        if row['mode'] != '2' or row['empty'] != '1' or row['round'] != wake['round']:
            break
        empty_play.append(row)
    return {
        'fixture': fuel_state(rows[fixture - 1]),
        'first_one_unit': fuel_state(rows[almost_empty - 1]),
        'first_empty': fuel_state(rows[empty - 1]),
        'first_top_tier': fuel_state(wake),
        'frames_from_fixture_to_empty': empty - fixture,
        'frames_from_one_unit_to_empty': empty - almost_empty,
        'fuel_path_pc_counts': {
            address: sum(int(row['detail'].split()[0]) for row in pc_events(events, address)
                         if fixture <= int(row['frame']) <= empty)
            for address in ('1B1F', '1ECC', '1F6D', '1F71')
        },
        'speed_changes': changes(window, 'tier', 'opponent_speed', 'alternate_speed'),
        'post_empty_player_target_changes': changes(empty_play, 'target_speed'),
    }


def bgm_loops(rows, cue):
    phases = changes(rows, 'music_phase')
    initial = first_row(rows, lambda row: int(row['voice_mask']) != 0, cue)
    if cue == 'normal_bgm':
        starts = [int(initial['frame'])]
        starts.extend(following['frame'] for before, following in zip(phases, phases[1:])
                      if before['music_phase'] == 3 and following['music_phase'] == 0)
    else:
        # Voice pair A for phases modulo 4 of 0 and 1; pair B for 2 and 3.
        starts = [int(initial['frame'])]
        starts.extend(following['frame'] + 1 for before, following in zip(phases, phases[1:])
                      if before['music_phase'] % 4 == 3 and following['music_phase'] % 4 == 0)
    return {'loop_start_frames': starts,
            'loop_period_frames': [b - a for a, b in zip(starts, starts[1:])],
            'phase_transitions': phases}


def audio_measurements(run, rows, events):
    trigger = next(row for row in events if row['kind'] == 'cue_trigger')
    started = int(trigger['frame'])
    work = rows[started:]
    cue_mask = 1 if run.cue == 'engine_tone' else 7
    active = [row for row in work if int(row['voice_mask']) & cue_mask]
    latch_rise = [int(row['frame']) for row in events
                  if row['kind'] == 'bang' and row['detail'].endswith(' 01')
                  and int(row['frame']) > started]
    latch_fall = [int(row['frame']) for row in events
                  if row['kind'] == 'bang' and row['detail'].endswith(' 00')
                  and latch_rise and int(row['frame']) >= latch_rise[0]]
    require(bool(active) == (run.cue != 'bang_crash'), f'{run.cue}: unexpected WSG activity')
    require(bool(latch_rise and latch_fall) == (run.cue == 'bang_crash'),
            f'{run.cue}: unexpected bang latch activity')
    voices = {str(voice): sum(bool(int(row['voice_mask']) & (1 << (voice - 1))) for row in work)
              for voice in (1, 2, 3)}
    first = int(active[0]['frame']) if active else None
    last = int(active[-1]['frame']) if active else None
    loop = bgm_loops(work, run.cue) if run.cue.endswith('_bgm') else None
    require(loop is None or loop['loop_period_frames'], f'{run.cue}: no complete loop measured')
    if active and loop is None:
        require(last < run.frames, f'{run.cue}: capture ended before cue stopped')
    return {
        'trigger_frame': started, 'trigger_source': trigger['detail'],
        'first_wsg_active_frame': first, 'last_wsg_active_frame': last,
        'wsg_span_frames': last - first + 1 if active and loop is None else None,
        'voice_active_frame_counts': voices, 'measured_window_frames': len(work),
        'cue_voice_mask': cue_mask if run.cue == 'engine_tone' else None,
        'concurrent_music': run.cue == 'engine_tone',
        'bang_latch_rise_frames': latch_rise, 'bang_latch_fall_frames': latch_fall,
        'bang_rising_edges': len(latch_rise), 'bang_falling_edges': len(latch_fall),
        'bang_latch_high_frames': latch_fall[0] - latch_rise[0] if latch_fall else None,
        'loop': loop,
    }


def score_value(hex_row):
    row = bytes.fromhex(hex_row)
    digits = bytes(row[4:] + row[:4]).replace(b'\x40', b'\0').replace(b'\x30', b'\0')
    if any(digit > 9 for digit in digits):
        return None
    return int(''.join(str(digit) for digit in digits))


def score_state(row):
    return {
        'frame': int(row['frame']), 'lives': int(row['lives']), 'record_latch': int(row['record']),
        'score_row': row['score_row'], 'record_row': row['record_row'],
        'score': score_value(row['score_row']), 'record': score_value(row['record_row']),
    }


def summarize(scenario, rows, events):
    transitions = changes(rows, 'mode', 'session', 'round', 'credits', 'lives', 'record')
    boot = pc_frames(events, '04F7')
    fixtures = [row for row in events if row['kind'] == 'fixture']
    summary = {'transitions': transitions, 'fixtures': fixtures}
    if boot:
        summary['normal_boot_frame'] = boot[0]
    addresses = ('0586', '0594', '06B9', '075A', '085E', '08BF', '090E', '0952', '09CA',
                 '0A85', '0A92', '0C04', '1006', '1379', '18C1', '19A1', '1A96', '1BAA',
                 '1BCD', '1C53', '1C66', '1E6B', '1E92', '208A', '20B1', '3CB2', '3CD4')
    summary['scene_pc_frames'] = {pc: pc_frames(events, pc) for pc in addresses if pc_frames(events, pc)}
    summary['irq_and_foreground_hit_counts'] = {
        address: sum(int(event['detail'].split()[0]) for event in pc_events(events, address))
        for address in ('01F0', '0C2C')
    }
    reads = {}
    for label, low, high in (('3500_357f', 0x3500, 0x357f), ('82f2_82f3', 0x82f2, 0x82f3)):
        access = [event for event in events if event['kind'] == 'read'
                  and low <= int(event['value'], 16) <= high]
        reads[label] = {
            'counts_by_pc': dict(Counter(event['detail'] for event in access)),
            'normal_mode_reads': sum(int(event['frame']) > boot[0] for event in access) if boot else None,
        }
    summary['watched_reads'] = reads
    if scenario == 'attract':
        title = pc_frames(events, '0594')
        demo = pc_frames(events, '0C04')
        crash = pc_frames(events, '18C1') + pc_frames(events, '1BAA')
        periods = [b - a for a, b in zip(title, title[1:])]
        require(len(periods) >= 2, 'attract did not complete two cycles')
        written = first_row(rows, lambda row: int(row['attract_word']) == 0xe03f
                            and int(row['frame']) > boot[0], 'native attract word write')
        summary['attract_word'] = {
            'native_e03f_write': observation(written, 'attract_word'),
            'observed_gameplay_data_reads': reads['82f2_82f3']['normal_mode_reads'],
        }
        summary['cycles'] = {
            'period_frames': periods, 'period_seconds': [frames / FRAME_HZ for frames in periods],
            'title_start': title, 'demo_start': demo, 'demo_crash': sorted(crash),
        }
        summary['maze'] = {
            'pages_by_pc': {
                pc: sorted({int(event['detail'].split()[1], 16) for event in pc_events(events, pc)})
                for pc in ('090E', '1379', '1396', '150C', '1DA2', '1DD4')
            },
            'post_overlay_grid': [
                {'frame': int(event['frame']), 'page': int(event['value']),
                 **dict(zip(('wall_mismatches_vs_page_30', 'wall_mismatches_vs_page_34', 'objects'),
                            map(int, event['detail'].split(','))))}
                for event in events if event['kind'] == 'grid'
            ],
        }
    elif scenario == 'credit':
        first_credit = first_row(rows, lambda row: row['credits'] == '1' and int(row['frame']) > 800, 'coin')
        audible = first_row(rows, lambda row: int(row['voice_mask']) != 0
                            and int(row['frame']) >= int(first_credit['frame']), 'physical coin sound')
        summary['credit_and_coin_cue'] = {'first_credit': int(first_credit['frame']),
                                         'first_wsg_voice': observation(audible, 'voice_mask', 'cue_id')}
    elif scenario in ('ordinary_exhaustion', 'challenging'):
        summary['exhaustion'] = fuel_measurements(rows, events)
    elif scenario == 'clear_and_lucky':
        pickup = pc_frames(events, '19A1')[:2]
        restored, = pc_frames(events, '1E92')[:1]
        tally_frames = pc_frames(events, '1F6D')
        require(len(pickup) == 2 and len(tally_frames) >= 2, 'missing native flag or tally path')
        checkpoints = {
            'before_lucky': pickup[0] - 1, 'lucky_empty': tally_frames[0],
            'fuel_restored': restored, 'before_tenth_flag': pickup[1] - 1,
            'tenth_flag': pickup[1], 'round_clear_empty': tally_frames[1],
        }
        summary['tally_checkpoints'] = {
            name: {**fuel_state(rows[index - 1]), **score_state(rows[index - 1]),
                   **observation(rows[index - 1], 'ord', 'flags')}
            for name, index in checkpoints.items()
        }
    elif scenario == 'new_record':
        reached, = pc_frames(events, '208A')[:1]
        game_over, = pc_frames(events, '1BCD')[:1]
        celebration, = pc_frames(events, '1C66')[:1]
        summary['high_score'] = {
            'seeded_equality': score_state(rows[reached - 2]),
            'native_latch_and_score_update': score_state(rows[reached - 1]),
            'game_over': score_state(rows[game_over - 1]),
            'celebration': score_state(rows[celebration - 1]),
            'game_over_to_celebration_frames': celebration - game_over,
        }
    elif scenario == 'service':
        summary['staff_credit_frames'] = pc_frames(events, '3DF0')
    return summary


def threshold(pointer):
    return {0x24c5: 20000, 0x24cd: 30000, 0x24d5: 40000, 0x24dd: 60000,
            0x24e5: None, 0x24ed: 80000, 0x24f5: 100000, 0x24fd: 120000}[pointer]


def service_threshold(value, multiplier):
    tens, ones = value >> 4, value & 15
    return (10 * tens + ones) * multiplier if tens <= 9 and ones <= 9 else None


def dip_results(paid, service, bonus_tiles):
    require(len(service) == 32, 'missing service DIP combinations')
    results = []
    for event in service:
        rank, bonus = (int(part, 16) for part in event['value'].split('/'))
        dsw, lives, rank_glyph, first, field_8006, second = map(int, event['detail'].split(','))
        row = paid[(rank, bonus)]
        require(dsw == 0xc0 | rank | bonus and int(row['dsw']) == dsw | 1, 'DIP selection mismatch')
        actual_lives = int(row['starting_lives'])
        require(actual_lives == int(row['lives']) == 3 + bool(rank & 8), 'paid lives decode mismatch')
        first_pointer, second_pointer = int(row['bonus1']), int(row['bonus2'])
        results.append({
            'difficulty_mask': rank, 'bonus_mask': bonus, 'service_frame': int(event['frame']),
            'service_display_lives': lives, 'service_rank': {65: 'Easy', 66: 'Medium', 67: 'Hard'}[rank_glyph],
            'service_bonus_display_values': [first, second], 'service_field_8006': field_8006,
            'service_bonus_vram_858b_859a': bonus_tiles[event['value']],
            'service_display_thresholds': [service_threshold(first, 1000),
                                           service_threshold(second, 10000) if first != 255 else None],
            'paid_frame': int(row['frame']), 'paid_starting_lives': actual_lives,
            'paid_bonus_pointers': [first_pointer, second_pointer],
            'paid_bonus_thresholds': [threshold(first_pointer), threshold(second_pointer)],
            'paid_initial_opponent_count': int(row['car_count']),
        })
    return results


def process(run, here):
    directory = BUILD / 'traces' / run.name
    directory.mkdir(parents=True, exist_ok=True)
    rows, frames_file = compress_tsv(here / 'frames.tsv', directory, run.frames)
    events, events_file = compress_tsv(here / 'events.tsv', directory, run.frames)
    info = {'frames': run.frames, 'last_screen_frame': int(rows[-1]['screen_frame']),
            'difficulty_mask': run.difficulty, 'bonus_mask': run.bonus,
            'artifacts': [frames_file, events_file],
            'run_sha256': sha256((frames_file['sha256'] + events_file['sha256']).encode('ascii')).hexdigest()}
    snapshots = []
    expected = SCREENS_BY_SCENARIO.get(run.scenario, '').split()
    actual = [row for row in events if row['kind'] == 'snapshot']
    require(sorted(row['value'] for row in actual) == sorted(expected),
            f'{run.name}: missing expected snapshots: {sorted(set(expected) - {row["value"] for row in actual})}')
    for row in actual:
        filename = row['value'] + '.png'
        image = verify_png(here / filename)
        shutil.copyfile(here / filename, SCREENS / filename)
        frame = int(row['frame'])
        snapshots.append({**fingerprint(SCREENS / filename), **image,
            'name': row['value'], 'scenario': run.scenario, 'frame': frame,
            'screen_frame': int(rows[frame - 1]['screen_frame']), 'witness': row['detail'],
        })
    if run.cue:
        info['measurements'] = audio_measurements(run, rows, events)
        metadata = AUDIO / run.cue / 'metadata.json'
        save_json(metadata, {'cue': run.cue, 'frame_rate_hz': FRAME_HZ, **info})
        info['metadata'] = fingerprint(metadata)
    elif run.scenario == 'dip_paid':
        info['paid_sample'] = first_row(rows, lambda row: row['mode'] == '2' and row['round'] == '2',
                                        f'first paid frame for {run.name}')
    elif run.scenario == 'dip_service':
        info['service_samples'] = [row for row in events if row['kind'] == 'dip_service']
        info['service_bonus_tiles'] = {row['value']: row['detail'] for row in events
                                       if row['kind'] == 'dip_bonus_tiles'}
    else:
        info['measurements'] = summarize(run.scenario, rows, events)
    return info, snapshots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mame', default='/usr/games/mame')
    parser.add_argument('--rompath', default='/home/rastamafugg/mame/roms')
    parser.add_argument('--jobs', type=int, default=min(6, os.cpu_count() or 1))
    args = parser.parse_args()
    if sys.platform == 'win32':
        script = subprocess.check_output(['wsl', '-e', 'wslpath', '-a', str(__file__)],
                                         text=True).strip()
        return subprocess.call(['wsl', '-e', 'python3', script, *sys.argv[1:]])
    version = subprocess.check_output([args.mame, '-version'], text=True).strip()
    require(version.startswith('0.220 '), f'MAME 0.220 required, found {version}')
    verify = subprocess.check_output([args.mame, '-rompath', args.rompath, '-verifyroms', 'nrallyx'], text=True)
    report = {
        'mame': version, 'set': 'nrallyx', 'rom_verification': verify.strip(),
        'frame_rate_hz': FRAME_HZ,
        'frame_convention': '1-based probe callbacks; screen_frame is the MAME screen counter. Inputs and fixtures execute after the CPU interval associated with their row.',
        'inputs': [fingerprint(LUA), fingerprint(Path(__file__).resolve()),
                   fingerprint(BUILD / 'z80-analysis.md'), fingerprint(BUILD / 'maincpu_live.bin')],
        'runs': {},
    }
    audio = {
        'coverage': 'Runtime requests with nonzero WSG volume-register measurements and bang-latch edges.',
        'limitations': ['WSG frequency, waveform, and raw register write values are excluded.',
                        'Bang sample playback length cannot be measured from the latch with sound disabled.',
                        'Engine output is measured on voice 1 with program-required gameplay music on voices 2–3.',
                        'Extra life plays its stream on voice 3 and also sets voice 1 volume at PC 27C1.'],
        'frame_rate_hz': FRAME_HZ,
        'cues': {},
    }
    SCREENS.mkdir(parents=True, exist_ok=True)
    AUDIO.mkdir(parents=True, exist_ok=True)
    screenshots, paid = [], {}
    with tempfile.TemporaryDirectory(prefix='nrallyx-probes-') as temporary:
        stage = Path(temporary)
        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            pending = [executor.submit(launch, run, stage, args) for run in jobs()]
            for completed in pending:
                run, here = completed.result()
                info, captures = process(run, here)
                screenshots.extend(captures)
                if run.scenario == 'dip_paid':
                    paid[(run.difficulty, run.bonus)] = info.pop('paid_sample')
                elif run.scenario == 'dip_service':
                    service = info.pop('service_samples')
                    service_bonus_tiles = info.pop('service_bonus_tiles')
                elif run.cue:
                    audio['cues'][run.cue] = {**info['measurements'], 'metadata': info['metadata']}
                report['runs'][run.name] = info
                print(f'{run.name}  {run.frames} frames  {len(captures)} screenshots', flush=True)
    unique = {capture['pixel_sha256'] for capture in screenshots}
    require(len(unique) == len(screenshots), 'duplicate screenshot pixels across scenario milestones')
    report['dip_matrix'] = dip_results(paid, service, service_bonus_tiles)
    report['total_probe_frames'] = sum(run['frames'] for run in report['runs'].values())
    save_json(AUDIO / 'audio-manifest.json', audio)
    save_json(SCREENS / 'screens-manifest.json', {'screenshots': screenshots})
    report['manifests'] = [fingerprint(path) for path in
                           (SCREENS / 'screens-manifest.json', AUDIO / 'audio-manifest.json')]
    save_json(BUILD / 'dynamic-probe-report.json', report)
    print(f'Validated {len(screenshots)} screenshots and {2 * len(report["runs"])} compressed TSVs.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)

