"""Generate original cue and pitch tables for the Phase 4 disk sequencer."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Each entry is (lane, priority, original pitch/duration/level phrases).
# Lanes are music/jingles, engine/warning and effects. Pitch is MIDI here,
# zero is a rest. These phrases do not use the arcade ROM's note data.
CUES = {
    "bang_crash": (2, 95, [(55, 3, 15), (46, 4, 13), (38, 7, 9), (37, 10, 5)]),
    "challenge_intro": (0, 70, [(71, 31, 11), (64, 17, 8), (77, 39, 12),
                                (0, 12, 0), (73, 53, 10), (65, 27, 8),
                                (68, 51, 9), (80, 61, 10), (75, 93, 6)]),
    "challenging_bgm": (0, 21, [(67, 53, 9), (75, 33, 9), (62, 41, 8), (0, 21, 0),
                                (69, 37, 9), (71, 29, 8), (77, 45, 9), (0, 49, 0)] * 5),
    "coin": (2, 51, [(76, 4, 10), (83, 5, 13), (80, 7, 7)]),
    # Keep the engine range above the GMC divider floor, even at -1 octave.
    "engine_tone": (1, 10, [(59, 60, 6), (60, 60, 5)]),
    "extra_life": (2, 81, [(69, 9, 12), (76, 7, 10), (81, 8, 12),
                           (78, 10, 9), (85, 15, 8)]),
    "flag": (2, 60, [(78, 5, 13), (74, 3, 8), (81, 6, 10)]),
    "fuel_tally_tick": (2, 40, [(81, 1, 9)]),
    "low_fuel": (1, 55, [(69, 10, 13), (0, 12, 0), (66, 10, 12), (0, 12, 0)] * 2),
    "new_record": (0, 88, [(70, 41, 13), (77, 23, 10), (81, 64, 11), (74, 33, 8),
                            (78, 47, 10), (86, 71, 11), (0, 13, 0), (82, 81, 9),
                            (84, 64, 7), (84, 60, 4)]),
    "normal_bgm": (0, 20, [(63, 43, 9), (70, 26, 9), (68, 39, 8), (0, 13, 0),
                           (65, 55, 9), (73, 32, 9), (67, 42, 8), (0, 58, 0)] * 5),
    "round_clear": (0, 74, [(65, 13, 11), (74, 16, 11), (72, 15, 10),
                            (77, 24, 12), (84, 39, 8)]),
    "service_credit": (2, 50, [(66, 6, 9), (72, 4, 11), (78, 6, 7)]),
    "smoke": (2, 50, [(60, 1, 12), (52, 1, 10), (45, 1, 8), (39, 2, 6)]),
    "special_flag": (2, 67, [(71, 5, 13), (80, 7, 12), (77, 6, 10), (85, 24, 9)]),
    "start_jingle": (0, 73, [(67, 21, 11), (74, 13, 10), (71, 29, 12),
                             (79, 34, 10), (0, 10, 0), (69, 21, 9),
                             (76, 24, 11), (82, 27, 11), (77, 62, 8)]),
}

LOWEST_NOTE = 24
# Reserve 12 indexes below every authored note for the octave option.
NOTE_COUNT = 72
TEMPLATES = ("pb1", "dac_triangle", "dac_square", "orch_triangle", "orch_square")


def timing_spec():
    return json.loads((ROOT / "spec" / "audio.json").read_text())["cues"]


def write_tables(work):
    lines = ["audio_cues"]
    streams = []
    inventory = []
    spec = timing_spec()
    if list(CUES) != [cue["id"] for cue in spec]:
        raise ValueError("Audio IDs differ from the cue spec")
    for cue in spec:
        name = cue["id"]
        lane, priority, phrase = CUES[name]
        loops = cue["loops"]
        ticks = cue["loop_frame"] if loops else cue["duration_frames"]
        # The source gives no active span for the crash sample.
        ticks = ticks if ticks is not None else 24
        tail = ticks - sum(length for _, length, _ in phrase)
        if loops and tail > 0:
            phrase = [*phrase, (0, tail, 0)]
        elif tail:
            raise ValueError(f"{name} phrase does not match its specified duration ({tail:+d})")
        label = f"cue_{name}"
        lines.extend((f"        fdb {label}", f"        fcb {lane | (0x80 if loops else 0)},{priority}"))
        streams.append(label)
        for note, length, level in phrase:
            if not (0 < length <= 65535 and 0 <= level <= 15
                    and (note == level == 0 or LOWEST_NOTE + 12 <= note < LOWEST_NOTE + NOTE_COUNT)):
                raise ValueError(f"Invalid event in {name}")
            streams.extend((f"        fdb {length}",
                            f"        fcb {note - LOWEST_NOTE + 1 if note else 0},{level}"))
        streams.append("        fdb 0")
        inventory.append(dict(id=name, ticks=ticks, loop=loops))
    lines.extend((*streams, "audio_pitches", "        fdb 0,0,0"))
    for note in range(LOWEST_NOTE, LOWEST_NOTE + NOTE_COUNT):
        hz = 440 * 2 ** ((note - 69) / 12)
        sn = max(1, min(1023, round(4_000_000 / (32 * hz))))
        ay = max(1, min(4095, round(1_789_772.5 / (16 * hz))))
        step = min(32767, round(hz * 65536 * (893 + 2) / 3_579_545))
        lines.append(f"        fdb {sn},{ay},{step}")
    (work / "disk_audio_data.inc").write_text("\n".join(lines) + "\n")
    return inventory


def compile_audio(work, assemble, source, runtime_symbols):
    inventory = write_tables(work)
    addresses = {name: runtime_symbols[name] for name in
                 ("fields", "disk_spurious", "disk_audio_post", "disk_audio_source_bit")}
    binary, symbols = assemble(work, "disk_audio", source / "disk_audio.asm", addresses)
    templates = {name: symbols[f"firq_{name}_end"] - symbols[f"firq_{name}"] for name in TEMPLATES}
    if not all(0 < size <= 48 for size in templates.values()):
        raise ValueError(f"FIRQ template exceeds fixed RAM: {templates}")
    return binary, dict(cues=inventory, symbols=symbols, templates=templates)
