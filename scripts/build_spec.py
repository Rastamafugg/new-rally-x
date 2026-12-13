#!/usr/bin/env python3
"""Build the full New Rally-X specification bundle and its manifest."""

from __future__ import print_function

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DOC_SCHEMAS = {
    "hardware": "hardware.schema.json",
    "flow": "flow.schema.json",
    "screens": "screens.schema.json",
    "mazes": "mazes.schema.json",
    "mechanics": "mechanics.schema.json",
    "events-animations": "events-animations.schema.json",
    "audio": "audio.schema.json",
    "options-debug": "options-debug.schema.json",
}
EVIDENCE_STATUSES = (
    "disassembled",
    "observed",
    "forced-fixture",
    "inferred",
    "unresolved",
    "port-extension",
)
ASSET_MANIFESTS = {
    "rom_manifest": "assets/arcade/rom-manifest.json",
    "tile_catalog": "assets/arcade/tiles.json",
    "sprite_catalog": "assets/arcade/sprites.json",
    "prom_catalog": "assets/arcade/proms.json",
    "waveform_catalog": "assets/arcade/waveforms.json",
    "radar_dot_catalog": "assets/arcade/radar_dots.json",
    "screens_manifest": "assets/arcade/screens/screens-manifest.json",
    "audio_manifest": "assets/arcade/audio/audio-manifest.json",
    "dynamic_probe_report": "build/nrallyx-re/dynamic-probe-report.json",
}


def read_json(relative_path):
    with (ROOT / relative_path).open("r", encoding="utf-8-sig") as source:
        return json.load(source)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def project_sha256(relative_path):
    path = ROOT / relative_path
    if not path.is_file():
        raise ValueError("required provenance file does not exist: {}".format(relative_path))
    return sha256_file(path)


def source_archive_sha256(source_path):
    archive = Path(source_path)
    if archive.is_file():
        return sha256_file(archive)
    if os.name == "nt":
        result = subprocess.run(
            ["wsl", "--exec", "sha256sum", str(source_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
        if result.returncode == 0:
            match = re.match(r"^([0-9A-Fa-f]{64})\s+", result.stdout)
            if match:
                return match.group(1).lower()
        raise ValueError(
            "cannot hash ROM archive {!r} in WSL: {}".format(
                source_path, result.stderr.strip() or result.stdout.strip()
            )
        )
    raise ValueError("ROM archive does not exist: {}".format(source_path))


def walk(value, path=()):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            for item in walk(child, path + (key,)):
                yield item
    elif isinstance(value, list):
        for index, child in enumerate(value):
            for item in walk(child, path + (index,)):
                yield item


def json_pointer(parts):
    if not parts:
        return ""
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def evidence_counts(documents):
    counts = dict((status, 0) for status in EVIDENCE_STATUSES)
    for document in documents.values():
        for _, node in walk(document):
            if not isinstance(node, dict):
                continue
            evidence = node.get("evidence")
            if isinstance(evidence, dict) and isinstance(evidence.get("status"), str):
                status = evidence["status"]
                if status in counts:
                    counts[status] += 1
    return counts


def unresolved_from_documents(documents):
    descriptions = {
        "unresolved_coordinate_tables": "The $3500-$357F blocks contain coordinates for open road, but no normal-mode reads were observed in the captured probes; their runtime purpose remains unresolved.",
        "carry": "Standalone meaning of the indirect carry adjustment remains unresolved.",
        "packet_gap": "Meaning of the one-byte gap in the sprite packet remains unresolved.",
        "unused_common": "Use of the common entity fields remains unresolved; the span can alias score-row data.",
    }
    named_evidence = set()
    for role, document in documents.items():
        for _, node in walk(document):
            if not isinstance(node, dict) or not isinstance(node.get("id"), str):
                continue
            evidence = node.get("evidence")
            if isinstance(evidence, dict) and evidence.get("status") == "unresolved":
                named_evidence.add((role, json.dumps(evidence, ensure_ascii=False, sort_keys=True)))
    items = {}
    for role, document in documents.items():
        for parts, node in walk(document):
            if not isinstance(node, dict):
                continue
            evidence = node.get("evidence")
            if not isinstance(evidence, dict) or evidence.get("status") != "unresolved":
                continue
            identifier = node.get("id")
            if not isinstance(identifier, str):
                evidence_key = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
                if (role, evidence_key) in named_evidence:
                    continue
                identifier = "unresolved_{}_{}".format(role.replace("-", "_"), len(items) + 1)
            item = {
                "id": identifier,
                "description": descriptions.get(
                    identifier,
                    node.get("role") or evidence.get("notes") or "Unresolved extraction finding: {}".format(identifier),
                ),
                "document_role": role,
                "path": json_pointer(parts),
                "evidence": evidence,
            }
            key = (role, identifier, json.dumps(evidence, ensure_ascii=False, sort_keys=True))
            if key not in items:
                items[key] = item

    items.update({
        ("flow", "attract_setup_word_82f2", "curated"): {
            "id": "attract_setup_word_82f2",
            "description": "The attract path writes $E03F to $82F2-$82F3; captured post-boot gameplay reads of the word are zero, so its later purpose remains unresolved.",
            "document_role": "flow",
            "evidence": {
                "status": "unresolved",
                "ram_addresses": ["$82F2", "$82F3"],
                "notes": "The attract probe records the $E03F setup write and zero normal-mode reads in captured runs.",
            },
        },
        ("mechanics", "unreferenced_rom_bytes", "curated"): {
            "id": "unreferenced_rom_bytes",
            "description": "The purpose of the unreferenced ROM bytes at $257F, $2B15-$2B16, $3E7F, and $3FFD remains unresolved.",
            "document_role": "mechanics",
            "evidence": {
                "status": "unresolved",
                "rom_addresses": ["$257F", "$2B15", "$2B16", "$3E7F", "$3FFD"],
                "notes": "The disassembly review identifies these bytes as unreferenced or isolated data.",
            },
        },
        ("audio", "bang_sample_waveform", "curated"): {
            "id": "bang_sample_waveform",
            "description": "The exact discrete bang sample waveform is unavailable because the MAME rallyx sample archive is absent.",
            "document_role": "audio",
            "evidence": {
                "status": "unresolved",
                "rom_addresses": ["$28AB", "$28BF"],
                "notes": "The bang latch trigger is known; no source sample archive is available to extract its waveform.",
            },
        },
        ("mechanics", "movement_corner_tie_break", "curated"): {
            "id": "movement_corner_tie_break",
            "description": "Movement preference at borderline subcell corner positions remains unresolved.",
            "document_role": "mechanics",
            "evidence": {
                "status": "unresolved",
                "rom_addresses": ["$10DF", "$1188"],
                "notes": "The branch behavior has not been confirmed with a dynamic replay at the tie positions.",
            },
        },
        ("screens", "coco3_tiled_layouts", "curated"): {
            "id": "coco3_tiled_layouts",
            "description": "CoCo 3 port-extension screen and map layouts remain pending Tiled authoring.",
            "document_role": "screens",
            "evidence": {
                "status": "unresolved",
                "notes": "These target-only layouts require authoring in Tiled before they can be specified.",
            },
        },
    })
    return sorted(items.values(), key=lambda item: item["id"])


def dynamic_capture_runs(probe_report):
    report_path = "build/nrallyx-re/dynamic-probe-report.json"
    source_hashes = {}
    for identifier, relative_path in ASSET_MANIFESTS.items():
        source_hashes[identifier] = {
            "path": relative_path,
            "sha256": project_sha256(relative_path),
        }
    static_run = {
        "id": "asset_manifests",
        "method": "other",
        "frames": [0, 0],
        "description": "SHA-256 receipts for source asset manifests and the dynamic probe report.",
        "hashes": source_hashes,
    }

    runs = [static_run]
    for name in sorted(probe_report.get("runs", {})):
        record = probe_report["runs"][name]
        artifacts = record.get("artifacts", [])
        hashes = {}
        actual_by_kind = {}
        for artifact in artifacts:
            relative_path = artifact.get("path")
            if not isinstance(relative_path, str):
                raise ValueError("probe run {} has an artifact without a path".format(name))
            actual_digest = project_sha256(relative_path)
            declared_digest = artifact.get("sha256")
            if not isinstance(declared_digest, str) or actual_digest.lower() != declared_digest.lower():
                raise ValueError("probe artifact SHA-256 mismatch: {}".format(relative_path))
            kind = Path(relative_path).name.split(".", 1)[0]
            key = kind + "_trace"
            if key in hashes:
                raise ValueError("duplicate artifact kind in probe run {}: {}".format(name, key))
            hashes[key] = {"path": relative_path, "sha256": actual_digest}
            actual_by_kind[kind] = actual_digest

        if "frames" not in actual_by_kind or "events" not in actual_by_kind:
            raise ValueError("probe run {} must include frame and event trace artifacts".format(name))
        computed_run_digest = hashlib.sha256(
            (actual_by_kind["frames"] + actual_by_kind["events"]).encode("ascii")
        ).hexdigest()
        if computed_run_digest.lower() != str(record.get("run_sha256", "")).lower():
            raise ValueError("probe run SHA-256 mismatch: {}".format(name))

        frame_count = record.get("frames")
        if not isinstance(frame_count, int) or isinstance(frame_count, bool) or frame_count < 1:
            raise ValueError("probe run {} has an invalid frame count".format(name))
        identifier = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_.-")
        if not identifier:
            raise ValueError("probe run has an invalid identifier: {!r}".format(name))
        runs.append({
            "id": identifier,
            "method": "mame-lua",
            "frames": [0, frame_count - 1],
            "description": "MAME Lua capture {}; run_sha256={}. Callback rows in the source report are 1-based.".format(
                name, computed_run_digest
            ),
            "hashes": hashes,
        })
    return sorted(runs, key=lambda run: run["id"])


def game_metadata(rom_manifest):
    machine_path = ROOT / "build/nrallyx-re/mame-listxml.xml"
    root = ET.parse(str(machine_path)).getroot()
    machine = next((item for item in root.iter("machine") if item.get("name") == "nrallyx"), None)
    if machine is None:
        raise ValueError("nrallyx machine metadata is missing from mame-listxml.xml")
    raw_title = rom_manifest.get("game", "New Rally-X (nrallyx)")
    title = raw_title.split(" (", 1)[0]
    return {
        "driver": "nrallyx",
        "title": title,
        "manufacturer": machine.findtext("manufacturer"),
        "year": int(machine.findtext("year")),
    }


def build_manifest(documents, common_schema, manifest_schema):
    rom_manifest = read_json("assets/arcade/rom-manifest.json")
    probe_report = read_json("build/nrallyx-re/dynamic-probe-report.json")
    report_source = rom_manifest.get("source_archive")
    if not isinstance(report_source, str) or not report_source:
        raise ValueError("ROM manifest does not name its source archive")

    document_entries = {}
    for role, schema_name in DOC_SCHEMAS.items():
        relative_path = "spec/{}.json".format(role)
        document_entries[role] = {
            "path": relative_path,
            "schema": schema_name,
            "sha256": project_sha256(relative_path),
        }

    rom_path = rom_manifest.get("program_rom", {}).get("output")
    if not isinstance(rom_path, str):
        raise ValueError("ROM manifest does not name the linear program ROM")
    linear_digest = project_sha256(rom_path)
    declared_linear_digest = rom_manifest.get("program_rom", {}).get("sha256")
    if not isinstance(declared_linear_digest, str) or linear_digest.lower() != declared_linear_digest.lower():
        raise ValueError("linear program ROM SHA-256 does not match rom-manifest.json")

    disassembly_path = "build/nrallyx-re/maincpu.asm"
    disassembly_digest = project_sha256(disassembly_path)
    capture_runs = dynamic_capture_runs(probe_report)
    counts = evidence_counts(documents)
    manifest = {
        "schema": "arcade-extraction-v1",
        "game": game_metadata(rom_manifest),
        "provenance": {
            "mame_version": probe_report["mame"],
            "rom_archive_sha256": source_archive_sha256(report_source),
            "linear_program_rom_sha256": linear_digest,
            "disassembly": {"path": disassembly_path, "sha256": disassembly_digest},
            "dynamic_capture_runs": capture_runs,
        },
        "documents": document_entries,
        "assets": {
            "rom_manifest": "assets/arcade/rom-manifest.json",
            "tiles": "assets/arcade/tiles.json",
            "sprites": "assets/arcade/sprites.json",
            "proms": "assets/arcade/proms.json",
            "waveforms": "assets/arcade/waveforms.json",
            "screens_dir": "assets/arcade/screens",
            "audio_dir": "assets/arcade/audio",
        },
        "evidence_summary": counts,
        "unresolved_items": unresolved_from_documents(documents),
    }
    if not isinstance(common_schema, dict) or not isinstance(manifest_schema, dict):
        raise ValueError("common and manifest schemas must be JSON objects")
    return manifest


def validate_manifest(manifest):
    from validate_extraction import ExtractionValidator

    validator = ExtractionValidator(ROOT / "spec", ROOT / "schemas")
    resolver_context = validator.load_schemas()
    if resolver_context is None:
        raise ValueError("unable to prepare schemas for manifest validation")
    validator.validate_json(manifest, "manifest.schema.json", "spec/manifest.json", resolver_context)
    if validator.errors:
        raise ValueError(json.dumps(validator.errors, indent=2, ensure_ascii=False, sort_keys=True))


def write_deterministic_json(path, value):
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    Path(path).write_bytes(encoded)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-subbuilders",
        action="store_true",
        help="generate the manifest from the current eight specification documents",
    )
    args = parser.parse_args(argv)

    if not args.skip_subbuilders:
        for script_name in ("build_spec_core.py", "build_spec_presentation.py"):
            subprocess.run([sys.executable, str(ROOT / "scripts" / script_name)], cwd=str(ROOT), check=True)

    common_schema = read_json("schemas/common.schema.json")
    manifest_schema = read_json("schemas/manifest.schema.json")
    documents = {role: read_json("spec/{}.json".format(role)) for role in DOC_SCHEMAS}
    manifest = build_manifest(documents, common_schema, manifest_schema)
    validate_manifest(manifest)
    write_deterministic_json(ROOT / "spec/manifest.json", manifest)
    print("spec/manifest.json: {} dynamic captures, {} unresolved items, {} evidence records".format(
        len(manifest["provenance"]["dynamic_capture_runs"]) - 1,
        len(manifest["unresolved_items"]),
        sum(manifest["evidence_summary"].values()),
    ))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("build_spec.py: {}".format(exc), file=sys.stderr)
        sys.exit(1)
