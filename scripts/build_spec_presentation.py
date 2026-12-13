"""Build presentation specifications from existing nrallyx extraction evidence."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
from validate_extraction import ExtractionValidator, walk

ROOT = Path(__file__).resolve().parent.parent
RE = "build/nrallyx-re"
TABLES = RE + "/rom-tables.json"
PROBES = RE + "/dynamic-probe-report.json"
SCHEMA = "arcade-extraction-v1"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def evidence(addresses="", *, status="disassembled", run=None, span=None, note=None, ram=""):
    record = {"status": status}
    if addresses:
        record["rom_addresses"] = ["$" + address for address in addresses.split()]
    if ram:
        record["ram_addresses"] = ["$" + address for address in ram.split()]
    if run:
        record["trace_run"] = run
    if span is not None:
        record["frame_range"] = list(span) if isinstance(span, tuple) else [span, span]
    if note:
        record["notes"] = note
    return record


def port(note=None):
    return evidence(status="port-extension", note=note)


def trace(run, span, addresses="", note=None, forced=False):
    return evidence(addresses, run=run, span=span, note=note,
                    status="forced-fixture" if forced else "observed")


def action(operation, **args):
    return {"operation": operation, "args": {key: {"literal": value} for key, value in args.items()}}


def predicate(name, **args):
    return {"predicate": name, "args": {key: {"literal": value} for key, value in args.items()}}


def compare(variable, value, operator="eq"):
    return {"operator": operator, "left": {"variable": variable}, "right": {"literal": value}}


def frames(value):
    return {"value": value, "unit": "arcade_frames"}


def point(x, y):
    return {"x": x, "y": y, "unit": "px"}


def rect(x, y, w, h):
    return dict(point(x, y), w=w, h=h)


def name(identifier):
    if identifier.startswith("coco_"):
        identifier = identifier[5:]
    return identifier.replace("_", " ").title()


def build_flow(probes):
    states = {}

    def state(identifier, category, screen, ev, actions=(), systems=(), rules=(), **extra):
        states[identifier] = {
            "id": identifier, "name": name(identifier), "category": category, "screen_id": screen,
            "entry_actions": list(actions), "per_frame_systems": list(systems), "exit_actions": [],
            "timers": [], "interruptible_by": [], "transitions": [],
            "reset_persistence_rules": [
                {"on": scope, "variables": variables.split(), "operation": op}
                for scope, op, variables in rules
            ],
            "evidence": ev, **extra,
        }

    def edge(source, target, ev, *, event=None, timer=None, guard=True, effects=(), cues=(), priority=20):
        trigger = {"kind": "frame"}
        if event:
            trigger = {"kind": "event", "event_id": event}
        if timer:
            trigger = {"kind": "timer", "timer_id": timer}
        states[source]["transitions"].append({
            "priority": priority, "trigger": trigger, "guard": guard, "target_state": target,
            "side_effects": list(effects), "audio_cues": list(cues), "evidence": ev,
        })

    def timed(source, target, duration, ev, **kwargs):
        timer = source + "_elapsed"
        states[source]["timers"].append({
            "id": timer, "duration": frames(duration), "start_on": "entry",
            "repeat": False, "pause_while": False, "evidence": ev,
        })
        edge(source, target, ev, timer=timer, **kwargs)

    attract = probes["runs"]["attract"]["measurements"]
    pcs = attract["scene_pc_frames"]
    start, setup, demo, crash, end = pcs["0586"][0], pcs["08BF"][0], pcs["0C04"][0], pcs["18C1"][0], pcs["0586"][1]
    attract_intervals = [
        ("attract_title_cast", start, setup, "0586 0594 06B9 06D9"),
        ("attract_demo_setup", setup, demo, "085E 08BF 090E 0952 0A92 0C04"),
        ("attract_demo_play", demo, crash, "0C04 0C2C 1DA2 1DD7 18C1"),
        ("attract_demo_crash", crash, end, "18C1 073D 0586"),
    ]
    state("boot_self_test", "self_test", "boot_self_test", trace("attract", (13, start), "3800 3967 39B1 39FA 390B"),
          [action("run_boot_checks")], ["watchdog"], [("boot", "reset", "credits scores record_latch")])
    state("service_test_mode", "service_test", "service_test_mode", trace("service", 850, "3804 38CC 3A52 3CA8"),
          [action("select_interrupt_mode", mode=2, vector="$3FFE")],
          ["watchdog", "service_dip_display", "service_inputs", "service_sound", "service_history"])
    state("service_staff_credit", "service_test", "service_staff_credit",
          trace("service", 1055, "3DDD 3DF0 3E0D"), [action("display_staff_credit")],
          ["watchdog", "service_inputs"])
    state("attract_title_cast", "attract", "attract_title_cast", trace("attract", (start, setup - 1), "0586 0594 0719"),
          [action("set_modes", isr=1, session=0), action("start_sequence", sequence_id="attract_title_reveal")],
          ["watchdog", "coin_poll", "tile_reveal"], attract_segment="title")
    state("attract_demo_setup", "attract", "attract_demo_play",
          trace("attract", (setup, demo - 1), "08BF 090E 1379 1391",
                "Grid compares to page $30. Attract placement temporarily consults page $34."),
          [action("set_modes", isr=3, session=0), action("setup_demo_grid", maze_id="maze_0",
                  steering_maze_id="maze_4_demo", internal_round=2)], ["watchdog", "coin_poll", "stage_opponents"],
          attract_segment="scripted_demo")
    foreground = ["publish_scroll_sprites", "integrate_actors", "publish_radar",
                  "stream_maze_edges", "dispatch_foreground_phase", "sound", "coin_poll"]
    state("attract_demo_play", "attract", "attract_demo_play",
          trace("attract", (demo, crash - 1), "0C04 0C4B 1DA2 1DD4", "Autonomous steering and smoke assistance."),
          [action("set_modes", isr=0, session=0), action("enable_demo_ai", maze_id="maze_4_demo")],
          foreground, attract_segment="scripted_demo")
    state("attract_demo_crash", "attract", "attract_demo_play", trace("attract", (crash, end - 1), "18C1 073D"),
          [action("set_modes", isr=3, session=0), action("play_crash_sequence")],
          ["watchdog", "coin_poll"], attract_segment="scripted_demo")
    state("credit_push_start", "coin_up", "credit_push_start", trace("credit", 862, "075A 0819 084C"),
          [action("set_modes", isr=1, session=2), action("show_credit_prompt")],
          ["watchdog", "coin_poll", "start_buttons", "start_lamps"])
    state("game_join_start", "other", None, trace("play", 931, "085E 0869 08BF"),
          [action("set_modes", isr=3, session=2), action("install_paid_irq", vector="$F7"),
           action("initialize_participants")], ["sound"],
          [("game", "reset", "scores lives participant_mask record_latch"), ("game", "preserve", "credits high_score")])
    state("round_setup", "other", "round_start", trace("play", (931, 1064), "08BF 08E7 0950 0984"),
          [action("initialize_round_or_restore_retry"), action("show_round", internal_round_offset=1)],
          ["build_maze_grid", "place_rocks_and_flags"],
          [("round", "reset", "round_flag_count flag_list fuel tier"),
           ("life", "preserve", "round_flag_count remaining_flags score"),
           ("life", "reset", "flag_ordinal special_multiplier fuel tier")])
    state("challenging_stage_intro", "stage_intro", "challenging_stage_intro",
          trace("challenging", (1065, 1530), "09CA 09F0 0A85 0A90",
                "465 frames from intro branch to $0A92 in the seeded round-three run.", True),
          [action("start_sequence", sequence_id="challenge_intro_sequence")], ["tile_reveal", "sound"])
    state("round_start_jingle", "ready", "round_start", trace("play", (1064, 1234), "0A92 0AAE 0C04 0C27",
          "First paid round takes 170 frames from $0A92 to activation. Later observed setups take 75. The game-join cue is requested earlier at $0869."),
          [action("start_sequence", sequence_id="round_start_staging")], ["stage_opponents", "sound", "grace_timer"])
    for identifier, category, cue in (
        ("gameplay_normal", "gameplay", "normal_bgm"),
        ("challenging_stage_play", "challenging_stage", "challenging_bgm"),
    ):
        state(identifier, category, identifier, evidence("01F0 0C04 0C27 0C4B", ram="8020 8021 8022",
              note="ISR mode 2, session 2. Foreground phases 0/2/4 steer, 1 runs opponent AI, 3 checks collisions, 5 publishes sprite assignment. Foreground phases can advance independently of vblank."),
              [action("set_modes", isr=2, session=2), action("request_audio", cue_id=cue)],
              foreground + ["consume_fuel", "collision_tests", "advance_elapsed_tier"])
    tally = probes["runs"]["clear_and_lucky"]["measurements"]["tally_checkpoints"]
    state("lucky_flag_tally", "tally", "lucky_flag_tally",
          trace("clear_and_lucky", (1255, tally["fuel_restored"]["frame"]), "1E6B 1E92 1EA7 1FA9",
                "Nonfinal paid pickup converts fuel, restores the saved pair and resets elapsed/empty/tier state.", True),
          [action("set_isr_mode", mode=3), action("snapshot_fuel"), action("start_tally", restore_fuel=True)],
          ["fuel_score_transfer", "sound"], [("round", "snapshot", "fuel_pair")])
    state("crash_life_lost", "life_lost", "crash_life_lost",
          trace("play", 2238, "03BA 18C1 1BAA 1960 18E1"),
          [action("set_isr_mode", mode=3), action("hide_player"), action("decrement_active_life")],
          ["crash_presentation", "sound"])
    state("round_clear_tally", "round_clear", "round_clear_tally",
          trace("clear_and_lucky", (tally["tenth_flag"]["frame"], tally["round_clear_empty"]["frame"]),
                "1A96 1AE9 1B0E 1B1C", "10th flag sets mode 3. Audio wait precedes countdown.", True),
          [action("set_isr_mode", mode=3), action("start_sequence", sequence_id="round_clear_sequence")],
          ["fuel_score_transfer", "sound"])
    state("player_switch_or_retry", "other", None, evidence("18E8 1919 191C 1933 1946 1CFC 1D06"),
          [action("select_surviving_side"), action("bind_active_player_rows"), action("apply_cocktail_flip")],
          rules=[("player", "preserve", "score lives round remaining_flags bonus_awards")])
    record = probes["runs"]["new_record"]["measurements"]["high_score"]
    over, celebrate = record["game_over"]["frame"], record["celebration"]["frame"]
    state("game_over", "game_over", "game_over", trace("new_record", (over, celebrate - 1), "1BCD 1C53 1C5F",
          "Entry is the last-life branch at $1BCD. Game-over sprites are committed 96 frames later.", True),
          [action("start_sequence", sequence_id="game_over_sequence")], ["sound", "presentation_wait"])
    state("new_record_celebration", "high_score_entry", "new_record_celebration",
          trace("new_record", celebrate, "1C66 1C91 1CEA",
                "Displays previous and new shared high score. There is no initials-input stage.", True),
          [action("start_sequence", sequence_id="new_record_sequence")], ["sound", "presentation_wait"],
          [("game", "preserve", "high_score")])
    menus = {
        "coco_main_menu": "coco_menu", "coco_options_menu": "options",
        "coco_keybinds_menu": "keybinds", "coco_high_score_table": "other", "coco_debug_menu": "debug_menu",
    }
    for identifier, kind in menus.items():
        state(identifier, "port_extension", identifier, port(), [action("open_menu", screen_id=identifier)],
              ["menu_navigation"], port_extension_kind=kind)

    active_service = predicate("service_dip_active")
    edge("boot_self_test", "service_test_mode", evidence("38CC 38DF"), guard=active_service, priority=0)
    edge("boot_self_test", "coco_main_menu", port(), guard=predicate("port_boot_menu_enabled"), priority=10)
    edge("boot_self_test", "attract_title_cast", trace("attract", start, "390B 0573 0586"),
         guard=predicate("boot_checks_finished"))
    edge("service_test_mode", "service_staff_credit", trace("service", 1055, "3DDD 3DF0 3E0D"),
         event="service_staff_credit_unlocked")
    for source in ("service_test_mode", "service_staff_credit"):
        edge(source, "boot_self_test", evidence("38E6 3904 390B"), guard={"not": active_service},
             effects=[action("run_flip_pattern_and_reset")], priority=0)
    ordered = []
    for identifier, first, last, addresses in attract_intervals:
        ev = trace("attract", (first, last - 1), addresses)
        duration = last - first
        ordered.append({"state_id": identifier, "measured_duration": frames(duration), "evidence": ev})
        credit_ev = trace("credit", 862, "1718 1738 075A",
                          "Trace interrupts title. Other attract phases share the credit check.")
        edge(identifier, "credit_push_start", credit_ev, guard=compare("credits", 0, "gt"), priority=5)
        states[identifier]["interruptible_by"].extend(["coin_inserted", "service_credit"])
    timed("attract_title_cast", "attract_demo_setup", setup - start, ordered[0]["evidence"])
    timed("attract_demo_setup", "attract_demo_play", demo - setup, ordered[1]["evidence"])
    for event in ("player_crash_enemy", "player_crash_rock"):
        edge("attract_demo_play", "attract_demo_crash", ordered[2]["evidence"], event=event)
    edge("attract_demo_play", "attract_title_cast", evidence("1A96 073D"), event="round_cleared")
    timed("attract_demo_crash", "attract_title_cast", end - crash, ordered[3]["evidence"])
    for count, button, branch in [(2, "start_2p", "0848"), (1, "start_1p", "083B")]:
        edge("credit_push_start", "game_join_start", evidence("0819 " + branch),
             event=button, guard=compare("credits", count, "ge"), priority=10 if count == 2 else 11,
             effects=[action("consume_credits_and_select_sides", count=count)], cues=["start_jingle"])
    edge("game_join_start", "round_setup", evidence("085E 08BF"), effects=[action("advance_round")])
    challenge = compare("internal_round", 3, "bit_clear")
    edge("round_setup", "challenging_stage_intro", evidence("0952 09CA 09D3"),
         guard={"all": [predicate("round_setup_complete"), challenge]}, cues=["challenge_intro"], priority=10)
    edge("round_setup", "round_start_jingle", evidence("0952 09CA 0A92"),
         guard={"all": [predicate("round_setup_complete"), {"not": challenge}]})
    edge("challenging_stage_intro", "round_start_jingle", evidence("0A85 0A8B 0A92"),
         guard=predicate("intro_wait_and_audio_idle"))
    for source in ("round_start_jingle", "lucky_flag_tally"):
        for target, guard in (("challenging_stage_play", challenge), ("gameplay_normal", {"not": challenge})):
            ready = "staging_finished" if source == "round_start_jingle" else "lucky_fuel_restored"
            edge(source, target, evidence("0AAE 0C04 0C27" if source == "round_start_jingle" else "1E92 1EA7"),
                 guard={"all": [predicate(ready), guard]})
    for source in ("gameplay_normal", "challenging_stage_play"):
        for event, pc in (("player_crash_enemy", "03BA 18C1"), ("player_crash_rock", "17C2 1BAA")):
            edge(source, "crash_life_lost", evidence(pc), event=event, priority=5, cues=["bang_crash"])
        edge(source, "round_clear_tally", evidence("1A96 1AA1 1AE9"),
             event="round_cleared", priority=10, cues=["round_clear"])
        edge(source, "lucky_flag_tally", evidence("1E62 1E70 1E76 1FA9"), event="flag_collected_lucky",
             guard=compare("round_flag_count", 10, "lt"))
    edge("crash_life_lost", "game_over", evidence("18E1 1BC6 1BCD"), guard=compare("active_lives", 0), priority=10)
    edge("crash_life_lost", "player_switch_or_retry", evidence("18E8 1919 1BC9"),
         guard=compare("active_lives", 0, "gt"))
    edge("round_clear_tally", "round_setup", evidence("1B0E 1B1C 08BF"), guard=predicate("round_tally_finished"),
         effects=[action("advance_round")])
    edge("player_switch_or_retry", "round_setup", evidence("18E8 191C 1933 1946 08E7"),
         guard=predicate("has_surviving_side"), effects=[action("select_retry_round_policy")])
    edge("player_switch_or_retry", "credit_push_start", evidence("1CFC 1D06 0573 075A"),
         guard={"all": [{"not": predicate("has_surviving_side")}, compare("credits", 0, "gt")]}, priority=10)
    edge("player_switch_or_retry", "attract_title_cast", evidence("1CFC 1D06 0573 0586"),
         guard={"all": [{"not": predicate("has_surviving_side")}, compare("credits", 0)]})
    timed("game_over", "new_record_celebration", celebrate - over,
          trace("new_record", (over, celebrate), "1BCD 1C5F 1C66", forced=True),
          guard=compare("record_latch", 1), cues=["new_record"])
    edge("game_over", "player_switch_or_retry", evidence("1C5F 1CFC"), guard={"all": [
        compare("record_latch", 0), predicate("game_over_wait_complete")]})
    edge("new_record_celebration", "player_switch_or_retry", evidence("1CA2 1CEA 1CFC"),
         guard=predicate("record_sequence_complete"))
    for identifier in states:
        if identifier not in menus and identifier not in ("boot_self_test", "service_test_mode", "service_staff_credit"):
            edge(identifier, "service_test_mode", evidence("045B 0460 3800"), guard=active_service, priority=0)
            states[identifier]["interruptible_by"].append("service_mode_enabled")
    edge("coco_main_menu", "attract_title_cast", port(), event="menu_attract")
    edge("coco_main_menu", "game_join_start", port(), event="menu_play",
         effects=[action("select_port_participants")], cues=["start_jingle"])
    edge("attract_title_cast", "coco_main_menu", port(), event="menu_open", priority=10)
    for identifier in menus:
        if identifier != "coco_main_menu":
            edge("coco_main_menu", identifier, port(), event="menu_open_" + identifier[5:].replace("_menu", ""))
            edge(identifier, "coco_main_menu", port(), event="menu_back")
    for item in states.values():
        item["transitions"].sort(key=lambda transition: transition["priority"])
    total = end - start
    assert total == 2601 == sum(item["measured_duration"]["value"] for item in ordered)
    seconds = total / probes["frame_rate_hz"]
    return {
        "schema": SCHEMA, "initial_state": "boot_self_test", "states": states,
        "attract_cycle": {
            "ordered_states": ordered, "total_cycle_duration": frames(total),
            "demo_sound_gating": {
                "enabled_when": compare("session_mode", 0, "ne"),
                "applies_to": ["normal_bgm", "challenging_bgm", "engine_tone", "smoke", "flag", "special_flag",
                               "bang_crash", "challenge_intro", "extra_life", "start_jingle", "round_clear",
                               "fuel_tally_tick", "low_fuel", "new_record"],
                "evidence": evidence("043F 0442 0448 044B 0C04 0C17", note=(
                    f"Uninterrupted attract cycle is {total:,} frames ({seconds:.2f} seconds at MAME refresh). "
                    "Demo session clears gameplay and presentation request bytes $89F4/$89F5 before the sound engine. "
                    "Coin and service-credit requests are held in $89F6."
                )),
            },
        },
    }


def build_screens(tables, captures):
    screens = {}
    video = evidence("0210 021E 0350 04A0 150C", note=(
        "Native raster is 288x224 with hardware-visible Y 16 through 239. Upright scrolling "
        "playfield occupies X 0 through 223 and fixed panel X 224 through 287. Apply MAME's "
        "3-pixel tilemap X alignment during compositing. Cocktail flip swaps panel sides and "
        "changes sprite and radar projection. Positions are upright logical coordinates."
    ))
    capture_groups = {
        "boot_self_test": ("boot-check",),
        "service_test_mode": ("service-mode",), "service_staff_credit": ("service-staff-credit",),
        "attract_title_cast": ("attract-title",),
        "attract_demo_play": ("attract-demo-start", "attract-demo-active", "attract-demo-crash"),
        "credit_push_start": ("credit-push-start",),
        "round_start": ("round1-start", "round2-start"),
        "gameplay_normal": ("round1-gameplay", "round1-smoke", "round1-flag-collected"),
        "challenging_stage_intro": ("challenging-stage-intro",),
        "challenging_stage_play": ("challenging-stage-active", "challenging-stage-exhausted"),
        "lucky_flag_tally": ("lucky-flag-tally",), "crash_life_lost": ("round1-crash",),
        "round_clear_tally": ("round-clear-tally",), "game_over": ("game-over",),
        "new_record_celebration": ("new-record",),
        "coco_main_menu": (), "coco_options_menu": (), "coco_keybinds_menu": (),
        "coco_high_score_table": (), "coco_debug_menu": (),
    }
    hud_screens = {
        "attract_title_cast", "attract_demo_play", "round_start", "gameplay_normal",
        "challenging_stage_intro", "challenging_stage_play", "lucky_flag_tally",
        "crash_life_lost", "round_clear_tally", "game_over", "new_record_celebration",
    }
    scrolling = hud_screens - {"attract_title_cast", "challenging_stage_intro", "new_record_celebration"}
    hud_fields = (
        ("high_score", "high_score", 224, 8, 64, 8, "hud_high_score", "decimal", 8, "8060", "2064"),
        ("player_1_score", "score", 224, 24, 64, 8, "hud_score", "decimal", 8, "score_row_p1", "0881"),
        ("player_2_score", "score", 224, 40, 64, 8, "hud_score", "decimal", 8, "score_row_p2", "08A2"),
        ("fuel", "fuel_gauge", 224, 64, 64, 8, "hud_fuel", "bar", None, "fuel_pair", "1F2F"),
        ("radar", "radar_dots", 224, 56, 64, 136, "radar", "markers", None, "radar_slots_and_flag_tiles", "02F4"),
        ("lives", "lives", 224, 192, 64, 16, "hud_lives", "icon_repeat", None, "active_lives", "0B24"),
        ("round", "round_number", 224, 208, 64, 8, "hud_round", "decimal", 2, "displayed_round", "0984"),
    )
    for identifier, capture_names in capture_groups.items():
        extension = identifier.startswith("coco_")
        ev = port("Proposed menu on a 288x224 reference canvas.") if extension else video
        full = rect(0, 0, 288, 224)
        play = rect(0, 0, 224, 224) if identifier in hud_screens else full
        layers = []
        regions = []
        fields = []

        def layer(key, kind, source, bounds):
            layers.append({"id": key, "kind": kind, "source_id": source, "bounds": bounds,
                           "priority_rules": [], "evidence": ev})

        def region(key, kind, bounds, owner, region_ev=None):
            regions.append({"id": key, "kind": kind, "bounds": bounds, "layer_id": owner,
                            "evidence": region_ev or ev})

        def field(key, kind, x, y, owner, format_kind, source, field_ev, width=None):
            fmt = {"kind": format_kind}
            if width:
                fmt.update(width=width, padding="space")
            fields.append({"id": key, "kind": kind, "position": point(x, y), "layer_id": owner,
                           "format": fmt, "alignment": "left", "palette": None, "source_id": source,
                           "update_trigger": predicate("field_value_changed", field=source), "evidence": field_ev})

        if extension:
            layer("menu", "overlay", identifier, full)
            region("menu_body", "other", rect(16, 32, 256, 176), "menu")
            for index, source in enumerate({
                "coco_main_menu": ["menu_selection", "shared_high_score"],
                "coco_options_menu": ["option_rows", "selected_option"],
                "coco_keybinds_menu": ["binding_rows", "capture_binding"],
                "coco_high_score_table": ["persistent_records"],
                "coco_debug_menu": ["debug_hook_rows", "fixture_status"],
            }[identifier]):
                field(source, "other", 16, 40 + 16 * index, "menu", "custom", source, ev)
        else:
            layer("background", "background_tilemap", "maze_tilemap" if identifier in scrolling else "scene_tilemap", play)
            region("playfield", "playfield" if identifier in scrolling else "other", play, "background")
            if identifier in hud_screens:
                layer("fixed_panel", "fixed_panel", "hud_tilemap", rect(224, 0, 64, 224))
                for key, kind, x, y, w, h, region_kind, fmt, width, source, pc in hud_fields:
                    owner = "radar_dots" if key == "radar" else "fixed_panel"
                    field_ev = evidence(pc, status="inferred",
                                        note="Field region is a layout anchor. ROM writers and capture establish exact placement.")
                    region(key, region_kind, rect(x, y, w, h), "fixed_panel", field_ev)
                    field(key, kind, x, y, owner, fmt, source, field_ev, width)
                layer("sprites", "sprites", "sprite_slots", play)
                layer("priority_tiles", "background_tilemap", "priority_background_tiles", play)
                layers[-1]["priority_rules"] = [
                    {"when": predicate("tile_priority_bit_set"), "relation": "above", "relative_to": "sprites"}
                ]
                layer("radar_dots", "radar_dots", "radar_slots", rect(224, 0, 64, 224))
            layer("banner", "overlay", "foreground_text_tiles", play)
            region("banner", "banner", play, "banner")
        if identifier in ("lucky_flag_tally", "round_clear_tally"):
            field("fuel_points", "bonus_tally", 224, 24, "fixed_panel", "decimal", "active_score",
                  evidence("1FA9 2061"), 8)
        if identifier == "credit_push_start":
            field("credits", "other", 136, 136, "banner", "decimal", "visible_credit_count",
                  evidence("2135 215E"), 2)
            field("bonus_thresholds", "other", 128, 104, "banner", "custom", "active_bonus_thresholds",
                  evidence("077D 07DD"))
        if identifier == "challenging_stage_intro":
            for key, addr, source in [
                ("stage_number", 0x854B + 3, "challenge_stage_index"),
                ("rock_count", 0x85CE + 2, "round_rock_count"),
                ("opponent_count", 0x864E + 2, "round_opponent_count"),
            ]:
                pos = tile_position(addr)
                field(key, "other", pos["x"], pos["y"], "banner", "decimal", source, evidence("0703 09F0 0A79"), 2)
        if identifier == "new_record_celebration":
            field("previous_record", "high_score", 64, 120, "banner", "decimal", "previous_high_score",
                  evidence("1CBE 1CCB"), 8)
            field("current_record", "high_score", 96, 120, "banner", "decimal", "high_score",
                  evidence("1CBE 1CCB"), 8)
        if identifier in ("service_test_mode", "service_staff_credit"):
            for key, dest in [("coinage", 0x8505), ("rank_and_lives", 0x8545), ("bonus_thresholds", 0x858B),
                              ("cabinet", 0x85C4), ("input_status", 0x8604)]:
                pos = tile_position(dest)
                field(key, "other", pos["x"], pos["y"], "banner", "custom", "service_" + key,
                      evidence("3A52 3C38 3CA8"))
        screens[identifier] = {
            "id": identifier, "name": name(identifier), "resolution": {"w": 288, "h": 224, "unit": "px"},
            "layers": layers, "regions": regions, "static_text": [], "dynamic_fields": fields,
            "captures": [
                {"path": captures[key]["path"], "trace_run": captures[key]["scenario"],
                 "frame": captures[key]["frame"], "sha256": captures[key]["sha256"]}
                for key in capture_names
            ],
            "evidence": ev,
        }

    text_tables = tables["text_tables"]

    def text_rows(screen, table_path, records, destinations, *, hud=False):
        assert len(records) == len(destinations)
        for index, (record, dest) in enumerate(zip(records, destinations)):
            if dest is None:
                continue
            address = record["start_address"]
            pointer = f"{TABLES}#/text_tables/{table_path}/{index}/decoded_ascii"
            if table_path == "service_footer_at_3dfc":
                pointer = f"{TABLES}#/text_tables/{table_path}/decoded_ascii"
            screens[screen]["static_text"].append({
                "text": pointer, "position": tile_position(dest, hud), "layer_id": "fixed_panel" if hud else "banner",
                "palette": ({"palette_id": "arcade_tile_palette", "attribute": "$" + record["color_byte"][2:]}
                            if "color_byte" in record else None),
                "rom_string_address": address,
                "evidence": evidence(address[1:], note="The text field identifies the existing decoded record by JSON Pointer."
                                     f" Destination tile address is ${dest:04X}."),
            })

    text_rows("attract_title_cast", "challenge_and_cast_streams/1/strings",
              text_tables["challenge_and_cast_streams"][1]["strings"],
              [0x8488, 0x84CA, 0x8527, 0x8567, 0x85A7, 0x85E7, 0x8627, 0x8687, 0x86E7])
    text_rows("challenging_stage_intro", "challenge_and_cast_streams/0/strings",
              text_tables["challenge_and_cast_streams"][0]["strings"],
              [0x84E4, 0x854B, 0x85CE, 0x864E, 0x86A4, 0x86E3])
    text_rows("credit_push_start", "length_prefixed_strings", text_tables["length_prefixed_strings"],
              [0x8566, 0x85E3, 0x866A, 0x866A, 0x85C2, 0x8602])
    text_rows("credit_push_start", "color_count_prefixed_strings", text_tables["color_count_prefixed_strings"],
              [0x8725, 0x8765])
    text_rows("new_record_celebration", "record_celebration_color_count_strings/records",
              text_tables["record_celebration_color_count_strings"]["records"],
              [0x8507, 0x8586, 0x85C9, 0x8686, 0x86C8])
    for screen in ("service_test_mode", "service_staff_credit"):
        text_rows(screen, "service_strings", text_tables["service_strings"],
                  [0x8504, 0x8505, 0x850D, 0x8545, 0x8584, 0x858B, 0x85C4, 0x8604, 0x8604])
    text_rows("service_staff_credit", "service_footer_at_3dfc", [text_tables["service_footer_at_3dfc"]],
              [0x8686])
    for screen in sorted(hud_screens):
        round_hud = screen != "attract_title_cast"
        text_rows(screen, "fixed_8tile_fragments", text_tables["fixed_8tile_fragments"],
                  [0x8040, 0x80A0, 0x8080, 0x80C0, 0x8120, 0x8380, 0x8140, 0x8180, 0x8140, 0x8140]
                  if round_hud else [0x8040] + [None] * 9, hud=True)
    assert sorted(key for group in capture_groups.values() for key in group) == sorted(captures)
    return {"schema": SCHEMA, "screens": screens}


def tile_position(address, hud=False):
    offset = address - (0x8000 if hud else 0x8400)
    return point((224 if hud else 0) + 8 * (offset % 32), 8 * (offset // 32) - 16)


def build_events(tables, probes, captures):
    sprites, tile_animations, procedures, sequences, events = [], [], [], [], []

    def sprite(identifier, actor, poses, ev, *, ticks=1, mode="hold_last", color=0, offsets=None):
        sprites.append({
            "id": identifier, "actor": actor, "evidence": ev, "completion": {"mode": mode},
            "frames": [
                {"sprite_id": packed >> 2, "flip_x": bool(packed & 1), "flip_y": bool(packed & 2),
                 "color": {"palette_id": "arcade_sprite_palette", "index": color},
                 "duration": frames(ticks), "offset": point(*(offsets[index] if offsets else (0, 0)))}
                for index, packed in enumerate(poses)
            ],
        })

    pose_table = tables["lookup_tables"]["directional_sprite_poses"]
    poses = [int(pose, 16) for pose in pose_table["sequences"][0]["pose_bytes"]]
    pose_ev = evidence("253A 2551 1DE5 1DF7 1E2E", note="Sprite index is packed pose >> 2. Bits 0 and 1 select X and Y flip.")
    for actor, color in [("player_car", 1), ("red_car", 2)]:
        for heading, packed in [("horizontal_positive", 0xF0), ("horizontal_negative", 0xF2),
                                ("vertical_positive", 0xFC), ("vertical_negative", 0xFD)]:
            sprite(f"{actor}_{heading}", actor, [packed], pose_ev, color=color)
        sprite(actor + "_pose_ring", actor, poses, evidence("1DE5 1E2E 253A 2551",
               note="Table order is the pose ring. Select a step toward the target using the ROM distance-6 branch."),
               mode="loop", color=color)
    sprite("red_car_smoke_spin", "red_car", poses, evidence("0185 0192 019D 01EB 0D39",
           note="Advance when lifecycle low two bits are zero. Initialize lifecycle to $88. Stop at lifecycle zero, clear stun and remove surviving smoke tiles."), ticks=4, mode="loop", color=2)
    for orientation, poses_pair, offset in [("upright", [0xE0, 0xE4], 16), ("flipped", [0xE3, 0xE7], -16)]:
        for index, packed in enumerate(poses_pair):
            sprite(f"game_over_{orientation}_{index}", "game_over_banner", [packed],
                   evidence("1C03 1C11 1C33 1C53", note="Two simultaneous sprite slots. Offsets are relative to first slot."),
                   color=0x26, offsets=[(index * offset, 0)])

    def tile_animation(identifier, kind, target, condition, phases, ev, mode="loop"):
        tile_animations.append({
            "id": identifier, "kind": kind, "target_id": target, "when": condition,
            "frames": [{"duration": frames(count), "actions": actions} for count, actions in phases],
            "completion": {"mode": mode}, "evidence": ev,
        })

    tile_animation("special_flag_radar_blink", "radar_blink", "special_flag_marker",
                   predicate("special_marker_present"),
                   [(14, [action("set_radar_marker_tile", tile_id=0x80)]),
                    (18, [action("set_radar_marker_tile", tile_id=0xC6)])],
                   evidence("03CD 03D6 03DB 1F8E 1F9C", ram="826F 82B4 82B5"))
    tile_animation("fuel_hud_low_switch", "other", "fuel",
                   compare("fuel_tens", 10, "lt"),
                   [(1, [action("use_fuel_hud_fragment", rom_ref="$2277"),
                         action("redraw_fuel_bar_from_active_attributes")])],
                   evidence("1EE9 1EF6 1F2F", note="The threshold switches the source fragment. The cue path is separate."),
                   "hold_last")
    for identifier, base, event, addresses in [
        ("smoke_patch", 0xBD, "smoke_deployed", "0FE7 1009 0185 01EB"),
        ("crash_patch", 0xB4, "player_crash", "1960 1994 1BED"),
    ]:
        tile_animation(identifier, "other", "playfield", predicate(event),
                       [(1, [action("paint_tile_patch", width=3, height=3, tile_id=base,
                                   last_tile_id=base + 8)])],
                       evidence(addresses), "hold_last")
    for identifier, kind, target, condition in [
        ("title_typewriter", "title_reveal", "attract_title_cast", "title_reveal_active"),
        ("challenge_typewriter", "banner_reveal", "challenging_stage_intro", "challenge_reveal_active"),
    ]:
        tile_animation(identifier, kind, target, predicate(condition),
                       [(1, [action("write_next_text_tile", terminator=0x20, blank=0x40)])],
                       evidence("0719 072C", note="One frame delay per written tile. End each line at its terminator."))
    tile_animation("extra_life_hud_update", "other", "lives", predicate("extra_life_awarded"),
                   [(1, [action("redraw_life_icons")])],
                   evidence("20B1 20BF", note="Immediate redraw and cue are established. A distinct arcade flash was not verified."),
                   "terminal")
    tile_animation("coco_extra_life_flash", "other", "lives", predicate("extra_life_awarded"),
                   [(4, [action("highlight_life_icons")]), (4, [action("redraw_life_icons")])],
                   port("Optional target HUD feedback."), "terminal")

    def procedure(identifier, kind, tick, finish, ev, *, cadence=None, lifetime=None):
        procedures.append({
            "id": identifier, "kind": kind, "lifetime": None if lifetime is None else frames(lifetime),
            "cadence": None if cadence is None else frames(cadence),
            "on_tick": tick, "on_finish": finish, "evidence": ev,
        })

    tally_tick = [action("select_transfer_ratio", first_round=first, last_round=last,
                         score_steps=score, fuel_steps=fuel, points_per_step=10)
                  for first, last, score, fuel in [(1, 3, 1, 3), (4, 7, 1, 2), (8, 11, 2, 3), (12, None, 2, 2)]]
    tally_tick += [action("apply_group_and_commit_partial_final_award"),
                   action("request_audio", cue_id="fuel_tally_tick")]
    for identifier, finish in [
        ("lucky_fuel_transfer", [action("restore_saved_fuel_and_reset_timer_tier"), action("resume_paid_play")]),
        ("round_clear_fuel_transfer", [action("advance_round")]),
    ]:
        procedure(identifier, "fuel_count_up", tally_tick, finish, evidence("1FA9 1FEF 2018 203F 205D 2061 210F",
                  note="Fuel steps are internal decrement calls. Score steps add ten points. Wait on the branch-specific vblank loop."))
    procedure("fuel_bar_shrink", "other",
              [action("redraw_fuel_bar", hud_code="$8144", attribute_row="$8940")], [],
              evidence("1F13 1F2F 1F5C"), cadence=1)
    procedure("score_digit_carry", "score_count_up",
              [action("increment_score_row", digit_offset=2, radix=10, points=10),
               action("check_shared_record_and_bonus_thresholds")], [],
              evidence("2064 208F 210F 2117 2129"), lifetime=0)
    procedure("radar_live_projection", "other", [
        action("project_upright_actor_dot", x_expression="(2*maze_x+224)&255", y_expression="157-2*maze_y",
               attr_bit0_expression="not carry(2*maze_x+224)", hidden_maze_y=100),
        action("project_flipped_actor_dot", x_expression="65-2*maze_x", y_expression="95+2*maze_y",
               attr_bit0=1, hidden_maze_y=100),
        action("project_flag_radar_tile", code_expression="0x8180+32*(x>>2)+(((y>>2)+4)&7)",
               attribute_offset=2048, flip_y_source_bit=1, flip_x_source_bit=1),
    ], [], evidence("02F4 0317 0350 0369 143F 146C 1F8E 1F9C"), cadence=1)
    procedure("flag_score_popup", "score_popup",
              [action("draw_flag_score_popup_tiles", tile_id=0xA0, max_ordinal_tile=0xA8,
                      zero_tile=0xAA, tenth_last_tile=0xAB)], [action("restore_road_when_popup_expires")],
              evidence("1A3D 1A53 1A62 1B9C", note="Pickup popup uses background tiles. Exact lifetime remains unresolved."))
    procedure("smoke_stun_cleanup", "smoke_dissipation",
              [action("tick_stun_lifecycle")], [action("clear_stun_and_replace_smoke_with_road", tile_id=0x81)],
              evidence("0D39 0185 01EB", note="Unhit patch lifetime remains unresolved."), cadence=1)

    def step(at, ev, actions=(), animations=(), cues=()):
        return {"at": frames(at), "actions": list(actions), "animation_ids": list(animations),
                "audio_cues": list(cues), "evidence": ev}

    def sequence(identifier, kind, address, steps, ev):
        sequences.append({"id": identifier, "kind": kind, "rom_address": "$" + address,
                          "steps": steps, "evidence": ev})

    attract = probes["runs"]["attract"]["measurements"]["scene_pc_frames"]
    timing = trace("attract", (attract["0586"][0], attract["08BF"][0]), "0594 0719 06B9 08BF")
    sequence("attract_title_reveal", "other", "0594", [
        step(0, timing, [action("initialize_cast_screen")], ["title_typewriter"]),
        step(attract["06B9"][0] - attract["0586"][0], timing, [action("finish_cast_reveal_and_wait")]),
        step(attract["08BF"][0] - attract["0586"][0], timing, [action("begin_demo_setup")]),
    ], timing)
    demo_ev = trace("attract", (attract["0C04"][0], attract["18C1"][0]), "0C04 1DA2 1DD4 1DD7 18C1",
                    "Autonomous opponent-style steering on page $34 with automatic smoke. The streaming grid was built from page $30.")
    sequence("attract_autonomous_demo", "other", "1DA2", [
        step(0, demo_ev, [action("start_autonomous_demo", grid_maze_id="maze_0",
                                 ai_maze_id="maze_4_demo", direction_input=255)]),
        step(attract["18C1"][0] - attract["0C04"][0], demo_ev,
             [action("observe_uninterrupted_demo_crash")], ["crash_patch"]),
    ], demo_ev)
    play = probes["runs"]["play"]["measurements"]["scene_pc_frames"]
    staging_ev = trace("play", (play["0A92"][0], play["0C04"][0]), "0A92 0AAE 0AB5 0BA1 0C04 0C27")
    sequence("round_start_staging", "stage_intro", "0A92", [
        step(0, staging_ev, [action("reset_viewport_stage_opponents_and_wait_for_cue_idle")]),
        step(play["0C04"][0] - play["0A92"][0], staging_ev,
             [action("observe_first_paid_activation", grace_ticks=90), action("enable_fuel")]),
    ], staging_ev)
    intro = probes["runs"]["challenging"]["measurements"]["scene_pc_frames"]
    intro_ev = trace("challenging", (intro["09CA"][0], intro["0A92"][0]), "09CA 09D3 09F0 0A85 0A90",
                     "Stage number is internal round divided by four.", True)
    sequence("challenge_intro_sequence", "stage_intro", "09CA", [
        step(0, intro_ev, [action("draw_challenge_stage_and_rules")], ["challenge_typewriter"], ["challenge_intro"]),
        step(intro["0A85"][0] - intro["09CA"][0], intro_ev, [action("hold_rules", native_halts=65)]),
        step(intro["0A92"][0] - intro["09CA"][0], intro_ev, [action("begin_round_start_staging")]),
    ], intro_ev)
    for identifier, pc in [("car_crash_sequence", "18C1"), ("rock_crash_sequence", "1BAA")]:
        ev = evidence(pc + " 1960 1994 18E1 1BC6")
        sequence(identifier, "crash_respawn", pc, [
            step(0, ev, [action("freeze_hide_player_and_resolve_life_loss")], ["crash_patch"], ["bang_crash"]),
        ], ev)
    tally = probes["runs"]["clear_and_lucky"]["measurements"]["tally_checkpoints"]
    clear_start = tally["tenth_flag"]["frame"]
    tally_capture = captures["round-clear-tally"]["frame"]
    first_clear_tally = next(
        int(row["frame"]) for row in trace_rows(probes, "clear_and_lucky", "events")
        if int(row["frame"]) >= clear_start and row["kind"] == "pc" and row["value"] == "1FA9"
    )
    assert tally_capture - first_clear_tally == 160
    clear_ev = trace("clear_and_lucky", (clear_start, tally["round_clear_empty"]["frame"]), "1AE9 1B0A 1B0E 1B1C",
                     "Intermediate and final offsets are from the seeded fixture.", True)
    sequence("round_clear_sequence", "round_clear_tally", "1AE9", [
        step(0, clear_ev, [action("freeze_on_tenth_flag_and_wait_for_clear_tune")], cues=["round_clear"]),
        step(first_clear_tally - clear_start, clear_ev, [action("observe_first_round_clear_tally")], ["round_clear_fuel_transfer"]),
        step(tally["round_clear_empty"]["frame"] - clear_start, clear_ev, [action("observe_empty_at_round_end")]),
    ], clear_ev)
    rec = probes["runs"]["new_record"]["measurements"]
    record_frames = rec["high_score"]
    over = record_frames["game_over"]["frame"]
    celebration = record_frames["celebration"]["frame"]
    over_ev = trace("new_record", (over, celebration), "1BCD 1C53 1C5F 1C66", forced=True)
    sequence("game_over_sequence", "game_over", "1BCD", [
        step(0, over_ev, [action("wait_and_remove_crash_tiles")]),
        step(rec["scene_pc_frames"]["1C53"][0] - over, over_ev,
             [action("publish_game_over_sprite_pair_by_orientation")]),
        step(celebration - over, over_ev, [action("branch_if_record_latched", state_id="new_record_celebration")]),
    ], over_ev)
    record_ev = trace("new_record", celebration, "1C66 1C91 1CA2 1CEA",
                      "Flash record attributes and alternate old/new score while cue is active.", True)
    sequence("new_record_sequence", "game_over", "1C66", [
        step(0, record_ev, [action("write_record_banner"), action("alternate_record_scores_until_audio_idle")],
             cues=["new_record"]),
    ], record_ev)

    def event(identifier, category, addresses="", *, trigger=None, animation=(), sequence_ids=(),
              cues=(), state=(), score=(), ev=None):
        events.append({
            "event_id": identifier, "category": category, "trigger": trigger or predicate("detect_" + identifier),
            "visual_effects": [{"kind": "start_animation", "target_id": item} for item in animation]
            + [{"kind": "play_sequence", "target_id": item} for item in sequence_ids],
            "audio_cues": list(cues), "state_side_effects": list(state), "score_side_effects": list(score),
            "evidence": ev or evidence(addresses),
        })

    event("coin_inserted", "system", "16C5 1718 173B 1769", cues=["coin"],
          state=[action("apply_coinage_and_queue_meter_pulse")])
    event("service_credit", "system", "16F6 1718", cues=["service_credit"], state=[action("add_service_credit")])
    event("start_1p", "system", "0819 083B", trigger=predicate("start_1p_pressed"))
    event("start_2p", "system", "0819 0848", trigger=predicate("start_2p_pressed"))
    event("game_started", "presentation", "085E 0869", sequence_ids=["round_start_staging"], cues=["start_jingle"],
          state=[action("initialize_game_participants")])
    event("round_started", "presentation", "0C04 0C17", animation=["fuel_bar_shrink", "radar_live_projection"],
          state=[action("choose_music_for_round_type"), action("enable_fuel")])
    event("challenging_stage_started", "presentation", "09CA 09D3", sequence_ids=["challenge_intro_sequence"],
          cues=["challenge_intro"], state=[action("initialize_challenge_speed_tier")])
    for kind, pc, cue in [("normal", "19AC", "flag"), ("special", "19B7", "special_flag"),
                          ("lucky", "1E62", "flag")]:
        effects = [action("remove_collected_flag_and_advance_round_count")]
        if kind == "special":
            effects.insert(0, action("enable_score_multiplier", multiplier=2))
        if kind == "lucky":
            effects.append(action("request_nonfinal_paid_fuel_tally"))
        event("flag_collected_" + kind, "gameplay", pc + " 1A3D 1A96", animation=["flag_score_popup"],
              cues=[cue], state=effects, score=[action("award_current_flag_ordinal", points_per_ordinal=100)])
    event("smoke_deployed", "gameplay", "0F67 0FA5 0FE7 1009", animation=["smoke_patch"], cues=["smoke"],
          state=[action("commit_paid_smoke_cost_and_up_to_three_patches", internal_fuel_steps=20)])
    event("enemy_stunned_by_smoke", "gameplay", "0D25 0D41 0185 01EB",
          animation=["red_car_smoke_spin", "smoke_stun_cleanup"], state=[action("set_stun_lifecycle", value=136)])
    event("enemy_car_collision", "gameplay", "17CD 1813 1868", state=[action("apply_opponent_knockback")])
    event("enemy_rock_collision", "gameplay", "1815 1855 1885", state=[action("apply_opponent_reversal")])
    event("low_fuel_warning", "gameplay", "0F5C 1EE9 1F10", animation=["fuel_hud_low_switch"], cues=["low_fuel"])
    event("fuel_exhausted", "gameplay", "1F6D 0482", animation=["fuel_bar_shrink"],
          state=[action("latch_empty_and_decelerate_toward_floor")])
    event("challenging_enemies_awakened", "gameplay", "1F71 03F6 043B 1B1F",
          state=[action("advance_elapsed_to_top_tier_at_end_of_fuel")],
          ev=trace("challenging", (2015, 2022), "1F71 03F6 043B 1B1F",
                   "Opponent speed became 768 at one unit remaining, seven frames before the first empty latch.", True))
    event("extra_life_awarded", "gameplay", "208F 20B1 20BF", animation=["extra_life_hud_update"],
          cues=["extra_life"], state=[action("increment_lives_and_mark_threshold_awarded")])
    for kind, pc, sequence_id in [("enemy", "18C1", "car_crash_sequence"), ("rock", "1BAA", "rock_crash_sequence")]:
        event("player_crash_" + kind, "gameplay", pc + " 1960", sequence_ids=[sequence_id], cues=["bang_crash"],
              state=[action("route_crash_by_session_and_lives")])
    event("round_cleared", "gameplay", "1A96 1AE9 1B1C", sequence_ids=["round_clear_sequence"],
          cues=["round_clear"], score=[action("award_remaining_fuel_through_tally")])
    event("game_over", "presentation", "1BCD 1C5F", sequence_ids=["game_over_sequence"],
          state=[action("resolve_side_elimination_after_presentation")])
    event("new_high_score_record", "gameplay", "2064 208A 1C66",
          score=[action("update_shared_record_and_latch_for_game_over")])
    event("new_record_celebration_started", "presentation", "1C66 1C91", sequence_ids=["new_record_sequence"],
          cues=["new_record"], ev=record_ev)
    event("service_mode_enabled", "system", "045B 0460 3800")
    event("service_staff_credit_unlocked", "presentation", "3DDD 3DF0 3E0D",
          state=[action("display_staff_credit", screen_id="service_staff_credit")],
          ev=trace("service", 1055, "3DDD 3DF0 3E0D"))
    for identifier in ("menu_open", "menu_attract", "menu_play", "menu_back", "menu_open_options",
                       "menu_open_keybinds", "menu_open_high_score_table", "menu_open_debug"):
        event(identifier, "port_extension", ev=port())
    return {"schema": SCHEMA, "sprite_animations": sprites, "tile_and_palette_animations": tile_animations,
            "procedural_animations": procedures, "scripted_sequences": sequences, "events": events}


def trace_rows(probes, scenario, kind):
    artifact = next(
        item for item in probes["runs"][scenario]["artifacts"] if item["path"].endswith(f"/{kind}.tsv.gz")
    )
    with gzip.open(ROOT / artifact["path"], "rt", encoding="utf-8", newline="") as source:
        yield from csv.DictReader(source, delimiter="\t")


def build_options(tables, probes, captures, cue_ids):
    switches = []
    matrix = probes["dip_matrix"]
    assert len(matrix) == 32
    assert {(row["difficulty_mask"], row["bonus_mask"]) for row in matrix} == {
        (difficulty, bonus) for difficulty in range(0, 0x40, 8) for bonus in range(0, 8, 2)
    }
    assert all(row["paid_starting_lives"] == 3 + bool(row["difficulty_mask"] & 8) for row in matrix)
    assert {row["paid_initial_opponent_count"] for row in matrix} == {1}
    machine = ET.parse(ROOT / RE / "mame-listxml.xml").find("./machine[@name='nrallyx']")
    switch_defs = {
        "Service Mode": ("service_mode", "A100", "045B", "select_service_mode"),
        "Coinage": ("coinage", "A100", "0505", "set_coinage"),
        "Difficulty": ("difficulty_cars", "A100", "051E", "decode_starting_lives"),
        "Bonus Life": ("bonus_life", "A100", "054A", "decode_bonus_thresholds"),
        "Cabinet": ("cabinet", "A080", "0567", "select_cabinet"),
    }

    def hexbyte(value):
        return f"${value:02X}"

    for node in machine.findall("dipswitch"):
        identifier, port_address, decode, operation = switch_defs[node.get("name")]
        default = int(next(value.get("value") for value in node.findall("dipvalue") if value.get("default") == "yes"))
        values = {}
        for value in node.findall("dipvalue"):
            raw = int(value.get("value"))
            values.setdefault(raw, {"value": hexbyte(raw), "label": value.get("name"),
                                    "behavioral_effect": [action(operation, mask_value=raw)]})
        ev = evidence(decode)
        effects = [action(operation)]
        if identifier == "difficulty_cars":
            effects = [action(operation, mask=8, base_lives=3, extra_if_set=1)]
            ev = evidence("051E 0527 3A68 3AB3", status="observed",
                          note="All 32 cases in dynamic-probe-report.json#/dip_matrix. "
                               "Service ranks and lives use all three bits. Paid lives use bit $08 and "
                               "the initial opponent count remains one in all runs.")
        if identifier == "bonus_life":
            values[0] = {"value": "$00", "label": "Off", "behavioral_effect": [action(operation, mask_value=0)]}
            effects = [action(operation, first_pointer_table="$2485", second_pointer_table="$24A5")]
            ev = evidence("054A 0563 2485 24A5 3A7D 3AC3", status="observed",
                          note="The probe matrix records both paid score thresholds and service-display values. "
                               "A service lives-display value of one can index outside the ordinary display pointer table.")
            for value in (2, 4, 6):
                values[value]["label"] = "Schedule selected by starting lives"
        if identifier in ("bonus_life", "difficulty_cars"):
            for row in sorted(matrix, key=lambda item: (item["difficulty_mask"], item["bonus_mask"])):
                value = row["difficulty_mask" if identifier == "difficulty_cars" else "bonus_mask"]
                run = "dip/paid-{difficulty_mask:02x}-{bonus_mask:02x}".format(**row)
                paid_first, paid_second = row["paid_bonus_thresholds"]
                service_first, service_second = row["service_display_thresholds"]
                values[value]["behavioral_effect"].append(action(
                    "verify_dip_case", trace_key=run, difficulty_mask=row["difficulty_mask"],
                    bonus_mask=row["bonus_mask"], paid_frame=row["paid_frame"], service_frame=row["service_frame"],
                    service_lives=row["service_display_lives"], service_rank=row["service_rank"],
                    paid_lives=row["paid_starting_lives"], paid_opponents=row["paid_initial_opponent_count"],
                    paid_first=paid_first, paid_second=paid_second, service_first=service_first,
                    service_second=service_second, service_vram=row["service_bonus_vram_858b_859a"],
                ))
        switches.append({"id": identifier, "port": "port_" + port_address, "mask": hexbyte(int(node.get("mask"))),
                         "values": [values[key] for key in sorted(values)], "default": hexbyte(default),
                         "rom_decode_address": "$" + decode, "behavioral_effect": effects, "evidence": ev})

    def service_check(identifier, kind, screen, pcs, actions, condition, ev=None):
        return {"id": identifier, "kind": kind, "screen_id": screen, "actions": actions, "pass_when": condition,
                "rom_addresses": ["$" + pc for pc in pcs.split()], "evidence": ev or evidence(pcs)}

    staff_frame = probes["runs"]["service"]["measurements"]["staff_credit_frames"][0]
    service = {
        "entry_trigger": compare("dip_A100", 1, "bit_clear"),
        "exit_condition": compare("dip_A100", 1, "bit_set"),
        "rom_addresses": ["$3800", "$3804", "$38CC", "$38DF", "$38E6", "$3904", "$390B", "$3FFE"],
        "checks": [
            service_check("program_rom_blocks", "rom", "boot_self_test", "3967 3984 3986 3FF9 3FFC",
                          [action("checksum_rom_blocks", start="$0000", blocks=4, bytes_per_block=4096,
                                  modulus=256, expected="$3FF9")], predicate("all_rom_checksums_match")),
            service_check("complementary_ram", "ram", "boot_self_test", "39B1 39ED 39FA",
                          [action("exercise_complementary_nibbles", bus_page=page, bytes_per_page=1024)
                           for page in ("$8000", "$8400", "$8800", "$8C00", "$9800", "$9C00")],
                          predicate("all_ram_banks_pass")),
            service_check("service_irq_and_input", "input", "service_test_mode", "3804 38CC 3A52 3C38 3CA8",
                          [action("initialize_service_irq", mode=2, i="$3F", vector_byte="$FE", handler="$3804"),
                           action("sample_active_low_ports", p1="$A000", p2="$A080"),
                           action("show_service_decoded_dips")], predicate("service_inputs_sampled")),
            service_check("sound_test", "sound", "service_test_mode", "382C 3CB2 3DB5",
                          [action("route_service_buttons_to_sound_requests", engine="$2580")],
                          predicate("service_sound_request_observed")),
            service_check("flip_tile_pattern", "grid", "service_test_mode", "38E6 38EE 3E1D 390B",
                          [action("run_flip_pattern_and_reset", flip_latch="$A183")],
                          predicate("service_exit_pattern_complete")),
            service_check("staff_credit_history", "other", "service_staff_credit", "3DDD 3DF0 3E0D 3E1C",
                          [action("compare_service_history", history="$8020", table="$3E0D", bytes=16,
                                  wildcard=255, sequence=" ".join(tables["easter_egg_sequence"]["values_hex"])),
                           action("display_staff_credit", screen_id="service_staff_credit")],
                          predicate("service_input_history_matches"),
                          trace("service", staff_frame, "3DDD 3DF0 3E0D")),
        ],
        "evidence": trace("service", (850, staff_frame), "3804 38CC 3A52 3CA8 3DF0"),
    }

    options = []

    def option(identifier, category, kind, default, *, choices=None, dip=None, reset="never", **extra):
        record = {"id": identifier, "label": name(identifier), "category": category, "kind": kind,
                  "default": default, "on_change": [action("apply_port_option", option_id=identifier)],
                  "persistence": reset, "evidence": port(), **extra}
        if choices:
            record["choices"] = [{"value": value, "label": label} for value, label in choices]
        if dip:
            record["dip_id"] = dip
        options.append(record)

    option("lives", "lives", "select", 3, choices=[(3, "3"), (4, "4")], dip="difficulty_cars")
    option("bonus_life_schedule", "bonus_life", "select", "arcade_dip_02", dip="bonus_life", choices=[
        ("off", "Off"), ("arcade_dip_02", "20,000 and 80,000 with 3 lives, 20,000 with 4 lives"),
        ("arcade_dip_04", "20,000 and 100,000 with 3 lives, 40,000 with 4 lives"),
        ("arcade_dip_06", "20,000 and 120,000 with 3 lives, 60,000 with 4 lives"),
    ])
    option("starting_round", "start_round", "integer", 1, minimum=1, maximum=19, step=1)
    option("cabinet_layout", "other", "select", "upright", dip="cabinet",
           choices=[("upright", "Upright"), ("cocktail", "Cocktail"), ("compact_hud", "Compact HUD")])
    option("audio_mix", "audio_mix", "select", "gmc_full",
           choices=[("gmc_full", "GMC music and effects"), ("gmc_effects", "GMC effects"), ("mute", "Mute")])
    option("music_volume", "audio_mix", "integer", 100, minimum=0, maximum=100, step=5)
    option("effects_volume", "audio_mix", "integer", 100, minimum=0, maximum=100, step=5)
    option("control_device", "controls", "select", "keyboard",
           choices=[("keyboard", "Keyboard"), ("joystick", "Joystick")])
    for key, binding in [("up", "UP"), ("down", "DOWN"), ("left", "LEFT"), ("right", "RIGHT"), ("smoke", "SPACE")]:
        option("bind_" + key, "controls", "keybind", binding,
               control={"action_id": key, "default_binding": binding})
    option("high_score_persistence", "other", "toggle", True)

    hooks = []

    def hook(identifier, kind, parameter_types, actions):
        hooks.append({
            "id": identifier, "kind": kind, "label": name(identifier), "enabled_when": predicate("debug_enabled"),
            "parameters": {key: {"type": value_type, "default": default}
                           for key, value_type, default in parameter_types},
            "actions": actions, "evidence": port(),
        })

    hook("round_select", "stage_select", [("round", "integer", 1)],
         [action("debug_select_round", minimum=1, maximum=19, load_through_round_setup=True)])
    hook("challenge_jump", "challenging_stage_jump", [("stage", "integer", 1)],
         [action("debug_select_round", conversion="4*stage-1", minimum_stage=1, maximum_stage=5)])
    hook("fuel_freeze", "fuel_freeze", [("enabled", "boolean", False)],
         [action("freeze_natural_fuel_ticks")])
    hook("instant_low_fuel", "fuel_drain", [], [action("seed_fuel_before_warning", remaining_units=101)])
    hook("empty_fuel", "fuel_drain", [], [action("seed_fuel_before_empty", remaining_units=1)])
    hook("invulnerability", "invulnerability", [("enabled", "boolean", False)],
         [action("gate_player_crash_handlers")])
    hook("instant_tenth_flag", "instant_round_clear", [],
         [action("seed_flag_count_and_supply_native_collision", count=9)])
    hook("radar_overlay", "radar_overlay", [("enabled", "boolean", False)], [action("show_debug_radar_projection")])
    hook("ai_overlay", "ai_overlay", [("enabled", "boolean", False)], [action("show_ai_cells_headings_and_tier")])
    hook("actor_inspector", "state_inspector", [("actor_slot", "integer", 0)], [action("inspect_actor_record")])
    hook("ram_inspector", "ram_inspector", [("address", "address", "$8000")], [action("inspect_runtime_memory")])
    hook("audio_cue_tester", "other", [("cue", "string", "start_jingle")],
         [action("test_selected_audio_cue", valid_ids=",".join(sorted(cue_ids)))])

    replay = []

    def checkpoint(run, frame, state, variables, *, screenshot=None, forced=False, addresses=""):
        record = {"at": frames(frame), "state_id": state, "expected_variables": variables, "expected_ram": {},
                  "evidence": trace(run, frame, addresses, forced=forced)}
        for key, address in [("mode", "$8020"), ("session", "$8021"), ("credits", "$8024"),
                             ("internal_round", "$81B0"), ("empty", "$8292"), ("record_latch", "$82D0")]:
            if key in variables:
                record["expected_ram"][address] = hexbyte(variables[key])
        if screenshot:
            capture = captures[screenshot]
            assert capture["frame"] == frame and capture["scenario"] == run
            record["capture"] = {"path": capture["path"], "sha256": capture["sha256"]}
        return record

    def fixture(run, kind, points, setup=(), forced=False):
        script = next(row for row in probes["inputs"] if row["path"] == "scripts/probe_nrallyx_arcade.lua")
        replay.append({
            "id": run, "kind": kind, "platform": "arcade", "initial_state": "boot_self_test", "seed": None,
            "setup": [action("run_mame_probe", scenario=run, callback_index_base=1,
                             inputs_applied_after_cpu_interval=True),
                      action("reset_from_power_on", difficulty_mask=0, bonus_mask=2), *setup],
            "input_sequence_id": run, "input_asset": {"path": script["path"], "sha256": script["sha256"]},
            "checkpoints": points,
            "evidence": trace(run, (points[0]["at"]["value"], points[-1]["at"]["value"]),
                              note="One-based probe callback numbers. The elapsed frame offset is callback minus one.",
                              forced=forced),
        })

    attract = probes["runs"]["attract"]["measurements"]["cycles"]
    fixture("attract", "attract", [
        checkpoint("attract", 13, "boot_self_test", {}, screenshot="boot-check"),
        checkpoint("attract", attract["title_start"][0], "attract_title_cast", {"mode": 1, "credits": 0}),
        checkpoint("attract", attract["demo_start"][0], "attract_demo_play", {"mode": 0, "session": 0}),
        checkpoint("attract", attract["demo_crash"][0], "attract_demo_crash", {"mode": 3}),
        checkpoint("attract", attract["title_start"][1], "attract_title_cast",
                   {"mode": 1, "cycle_frames": attract["period_frames"][0]}),
    ])
    fixture("credit", "attract", [
        checkpoint("credit", 862, "credit_push_start", {"mode": 1, "session": 2, "credits": 1}, screenshot="credit-push-start"),
        checkpoint("credit", 879, "credit_push_start", {"first_coin_voice_mask": 1}, addresses="294A 2984"),
    ])
    fixture("play", "gameplay", [
        checkpoint("play", 1235, "gameplay_normal", {"mode": 2, "internal_round": 2}, screenshot="round1-start"),
        checkpoint("play", 1275, "gameplay_normal", {"mode": 2}, screenshot="round1-smoke"),
        checkpoint("play", 2239, "crash_life_lost", {"mode": 3}, screenshot="round1-crash"),
        checkpoint("play", 4211, "game_over", {}, screenshot="game-over"),
    ])
    run = "challenging"
    exhaustion = probes["runs"][run]["measurements"]["exhaustion"]
    fixture(run, "gameplay", [
        checkpoint(run, 1466, "challenging_stage_intro", {"internal_round": 4},
                   screenshot="challenging-stage-intro", forced=True),
        checkpoint(run, 1605, "challenging_stage_play", {"mode": 2, "opponent_speed": 0},
                   screenshot="challenging-stage-active", forced=True),
        checkpoint(run, exhaustion["first_one_unit"]["frame"], "challenging_stage_play",
                   {"remaining_units": 1, "opponent_speed": 768, "empty": 0}, forced=True),
        checkpoint(run, exhaustion["first_empty"]["frame"], "challenging_stage_play",
                   {"remaining_units": 0, "empty": 1}, forced=True),
    ], [action("seed_internal_round_before_increment", callback=929, value=3),
        action("seed_fuel_pair_and_reset_divider", callback=1804, units=1, tens=3)], forced=True)
    run = "ordinary_exhaustion"
    exhaustion = probes["runs"][run]["measurements"]["exhaustion"]
    fixture(run, "gameplay", [
        checkpoint(run, exhaustion[key]["frame"], "gameplay_normal",
                   {field: exhaustion[key][field] for field in
                    ("mode", "remaining_units", "target_speed", "opponent_speed", "empty")}, forced=True)
        for key in ("fixture", "first_one_unit", "first_empty")
    ] + [
        checkpoint(run, point["frame"], "gameplay_normal", {"target_speed": point["target_speed"]}, forced=True)
        for point in exhaustion["post_empty_player_target_changes"][1:]
    ], [action("seed_fuel_pair_and_reset_divider", callback=1354, units=1, tens=10)], forced=True)
    run = "clear_and_lucky"
    checkpoints = probes["runs"][run]["measurements"]["tally_checkpoints"]
    tally_points = []
    for key, target in [("before_lucky", "gameplay_normal"), ("lucky_empty", "lucky_flag_tally"),
                        ("fuel_restored", "gameplay_normal"), ("tenth_flag", "round_clear_tally"),
                        ("round_clear_empty", "round_clear_tally")]:
        sample = checkpoints[key]
        tally_points.append(checkpoint(run, sample["frame"], target,
                                       {field: sample[field] for field in ("mode", "flags", "score", "remaining_units", "empty")},
                                       forced=True))
    tally_points.append(checkpoint(run, 2294, "gameplay_normal", {"mode": 2, "internal_round": 3},
                                   screenshot="round2-start", forced=True))
    fixture(run, "gameplay", tally_points, [action("place_lucky_flag_at_player", callback=1254, slot=8),
            action("seed_nine_flags_and_place_normal_at_player", callback=1617, slot=0)], forced=True)
    run = "new_record"
    result = probes["runs"][run]["measurements"]["high_score"]
    fixture(run, "gameplay", [
        checkpoint(run, result[key]["frame"], target,
                   {
                       "score": result[key]["score"], "high_score": result[key]["record"],
                       "lives": result[key]["lives"], "record_latch": result[key]["record_latch"],
                   }, forced=True)
        for key, target in [("seeded_equality", "gameplay_normal"), ("native_latch_and_score_update", "gameplay_normal"),
                            ("game_over", "game_over"), ("celebration", "new_record_celebration")]
    ], [action("seed_score_at_record_equality_and_last_life", callback=1254),
        action("place_normal_flag_at_player", callback=1254, slot=0)], forced=True)
    fixture("service", "service", [
        checkpoint("service", 850, "service_test_mode", {}, screenshot="service-mode"),
        checkpoint("service", staff_frame, "service_staff_credit", {}, screenshot="service-staff-credit"),
    ], [action("enable_service_dip"), action("play_service_history", first_callback=888, stride=11,
                                            button_hold=5, smoke_first=880, smoke_hold=198)])
    return {"schema": SCHEMA, "dip_switches": switches, "service_test_mode": service, "coco_port_options": options,
            "debug_and_verification_features": {"runtime_hooks": hooks, "replay_fixtures": replay}}


def validate(documents, cue_ids, probes):
    validator = ExtractionValidator(ROOT / "spec", ROOT / "schemas")
    resolver = validator.load_schemas()
    if resolver is None:
        return validator.errors

    # Supply the hardware RAM map and source audio catalog for validation of
    # these four documents independently of the full bundle manifest.
    validator.documents.update(documents)
    validator.documents["audio"] = {"cues": [{"id": cue} for cue in sorted(cue_ids)]}
    hardware = ROOT / "spec/hardware.json"
    if hardware.is_file():
        validator.documents["hardware"] = read("spec/hardware.json")
    else:
        validator.documents["hardware"] = {"memory_map": [
            {"id": "video_ram", "kind": "vram", "range": {"start": "$8000", "end": "$8FFF"}},
            {"id": "work_ram", "kind": "work_ram", "range": {"start": "$9800", "end": "$9FFF"}},
        ]}
    for role in ("mazes", "audio"):
        if (ROOT / "spec" / (role + ".json")).is_file():
            validator.documents[role] = read("spec/" + role + ".json")
    ram_ranges = [
        (int(region["range"]["start"][1:], 16), int(region["range"]["end"][1:], 16))
        for region in validator.documents["hardware"]["memory_map"]
        if region["kind"] in ("vram", "attribute_ram", "work_ram")
    ]
    reference_ids = {item["event_id"] for item in documents["events-animations"]["events"]}
    events_doc = documents["events-animations"]
    animation_ids = {
        item["id"] for family in ("sprite_animations", "tile_and_palette_animations", "procedural_animations")
        for item in events_doc[family]
    }
    sequence_ids = {item["id"] for item in events_doc["scripted_sequences"]}
    for state in documents["flow"]["states"].values():
        for transition in state["transitions"]:
            event_id = transition["trigger"].get("event_id")
            if event_id is not None and event_id not in reference_ids:
                validator.error("event_reference", state["id"], event_id)
    for item in events_doc["events"]:
        for effect in item["visual_effects"]:
            ids = sequence_ids if effect["kind"] == "play_sequence" else animation_ids
            if effect["target_id"] not in ids:
                validator.error("animation_reference", item["event_id"], effect["target_id"])
    for sequence in events_doc["scripted_sequences"]:
        for step in sequence["steps"]:
            for identifier in step["animation_ids"]:
                if identifier not in animation_ids:
                    validator.error("animation_reference", sequence["id"], identifier)
    for key, document in documents.items():
        source = "spec/" + key + ".json"
        validator.json_files[ROOT / source] = document
        validator.validate_json(document, key + ".schema.json", source, resolver)
        validator.check_embedded_paths_and_hashes(document, source)
        # Check ranges locally because the shared validator's hex parser may
        # return None for valid strings.
        for location, node in walk(document):
            if not isinstance(node, dict):
                continue
            for field in ("rom_addresses", "ram_addresses"):
                allowed = ((0, 0x3FFF),) if field == "rom_addresses" else ram_ranges
                for address in node.get(field, []):
                    try:
                        parsed = int(address[1:] if address.startswith("$") else address, 16)
                    except ValueError:
                        validator.error("address_format", str(location), address)
                        continue
                    if not any(first <= parsed <= last for first, last in allowed):
                        validator.error("address_range", str(location), address)
    for screen in documents["screens"]["screens"].values():
        layers = {layer["id"] for layer in screen["layers"]}
        for group in ("regions", "dynamic_fields", "static_text"):
            for item in screen[group]:
                if item["layer_id"] not in layers:
                    validator.error("layer_reference", screen["id"], item["layer_id"])
        for item in screen["captures"]:
            trial = probes["runs"][item["trace_run"]]
            if item["frame"] > trial["frames"]:
                validator.error("capture_frame", screen["id"], str(item["frame"]))
    for fixture in documents["options-debug"]["debug_and_verification_features"]["replay_fixtures"]:
        scenario = fixture["id"]
        checkpoints = {point["at"]["value"]: point for point in fixture["checkpoints"]}
        for row in trace_rows(probes, scenario, "frames"):
            point = checkpoints.pop(int(row["frame"]), None)
            if point is None:
                continue
            measured = {key: int(row[key]) for key in (
                "mode", "session", "credits", "flags", "lives", "empty", "target_speed", "opponent_speed"
            )}
            measured["internal_round"] = int(row["round"])
            measured["record_latch"] = int(row["record"])
            measured["remaining_units"] = 10 * int(row["fuel_tens"]) + int(row["fuel_units"])
            for key, expected in point["expected_variables"].items():
                if key in measured and expected != measured[key]:
                    validator.error("replay_checkpoint", scenario, f"frame {row['frame']} {key}: {measured[key]} != {expected}")
        for frame in checkpoints:
            validator.error("replay_checkpoint", scenario, f"missing trace frame {frame}")
    validator.check_references()
    validator.check_addresses()
    return validator.errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate existing files and compare them to regenerated data")
    args = parser.parse_args()
    tables = read(TABLES)
    probes = read(PROBES)
    captures = {item["name"]: item for item in read("assets/arcade/screens/screens-manifest.json")["screenshots"]}
    cue_ids = set(read("assets/arcade/audio/audio-manifest.json")["cues"])
    documents = {
        "flow": build_flow(probes),
        "screens": build_screens(tables, captures),
        "events-animations": build_events(tables, probes, captures),
        "options-debug": build_options(tables, probes, captures, cue_ids),
    }
    output = {key: (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
              for key, doc in documents.items()}
    if args.check:
        existing = {}
        for key, data in output.items():
            path = ROOT / "spec" / (key + ".json")
            actual = path.read_bytes()
            if actual != data:
                parser.exit(1, f"{path} differs from the generated specification\n")
            existing[key] = json.loads(actual)
        documents = existing
    errors = validate(documents, cue_ids, probes)
    if errors:
        print(json.dumps(errors, indent=2), file=sys.stderr)
        return 1
    if not args.check:
        (ROOT / "spec").mkdir(exist_ok=True)
        for key, data in output.items():
            (ROOT / "spec" / (key + ".json")).write_bytes(data)
    for key, data in output.items():
        print(f"spec/{key}.json: {len(data):,} bytes, 0 validation errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
