#!/usr/bin/env python3
"""Validate an arcade-extraction-v1 bundle and its cross-document references."""

from __future__ import print_function

import argparse
import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path


SCHEMA_FILES = (
    "audio.schema.json",
    "common.schema.json",
    "events-animations.schema.json",
    "flow.schema.json",
    "hardware.schema.json",
    "manifest.schema.json",
    "mazes.schema.json",
    "mechanics.schema.json",
    "options-debug.schema.json",
    "screens.schema.json",
)

EVIDENCE_STATUSES = (
    "disassembled",
    "observed",
    "forced-fixture",
    "inferred",
    "unresolved",
    "port-extension",
)

RAM_KINDS = {
    "vram",
    "attribute_ram",
    "color_ram",
    "sprite_ram",
    "radar_ram",
    "overlay_ram",
    "work_ram",
}


def json_path(parts):
    result = "$"
    for part in parts:
        if isinstance(part, int):
            result += "[{}]".format(part)
        elif re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(part)):
            result += "." + str(part)
        else:
            result += "[{}]".format(json.dumps(str(part), ensure_ascii=False))
    return result


def walk(value, path=()):
    """Yield every JSON node and its path tuple."""
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            for item in walk(child, path + (key,)):
                yield item
    elif isinstance(value, list):
        for index, child in enumerate(value):
            for item in walk(child, path + (index,)):
                yield item


def parse_hex_address(value):
    if not isinstance(value, str):
        return None
    match = re.match(r"^(?:\$|0[xX])([0-9A-Fa-f]+)$", value)
    if not match:
        return None
    try:
        return int(match.group(1), 16)
    except ValueError:
        return None


def static_operand(value):
    """Unwrap a schema Operand literal; variable operands are not statically resolvable."""
    if isinstance(value, dict):
        if "literal" in value:
            return value["literal"]
        if "variable" in value:
            return None
    return value


def read_json_file(path):
    with path.open("r", encoding="utf-8-sig") as source:
        return json.load(source)


class ExtractionValidator(object):
    def __init__(self, spec_dir, schemas_dir, repository=False):
        self.repository = repository
        self.skipped = set()
        self.spec_dir = Path(spec_dir).expanduser().resolve()
        self.project_root = self.spec_dir.parent
        self.schemas_dir = Path(schemas_dir).expanduser().resolve()
        self.errors = []
        self.warnings = []
        self.schemas = {}
        self.schema_paths = {}
        self.documents = {}
        self.document_paths = {}
        self.json_files = {}
        self.manifest = None
        self.rom_manifest = None
        self.files_seen = set()
        self.hashes_seen = set()
        self.hash_checks = 0
        self.address_checks = 0
        self.schema_check_count = 0

    def error(self, category, path, message):
        self.errors.append({
            "category": category,
            "path": str(path),
            "message": str(message),
        })

    def warning(self, category, path, message):
        self.warnings.append({
            "category": category,
            "path": str(path),
            "message": str(message),
        })

    def resolve_path(self, raw_path):
        raw = str(raw_path)
        candidate = Path(raw.replace("/", os.sep))
        if candidate.is_absolute():
            return candidate.resolve()
        project_candidate = (self.project_root / candidate).resolve()
        if project_candidate.exists():
            return project_candidate
        spec_candidate = (self.spec_dir / candidate).resolve()
        if spec_candidate.exists():
            return spec_candidate
        return project_candidate

    def display_file(self, path):
        try:
            return path.resolve().relative_to(self.project_root).as_posix()
        except (ValueError, OSError):
            return str(path)

    def check_file(self, raw_path, source, expected_hash=None, directory=False):
        if not isinstance(raw_path, str) or not raw_path:
            return None
        path = self.resolve_path(raw_path)
        display = self.display_file(path)
        # Only locally generated reverse-engineering evidence is optional.
        if self.repository and display.startswith("build/nrallyx-re/"):
            self.skipped.add(display)
            return path
        key = (str(path), bool(directory))
        if key not in self.files_seen:
            self.files_seen.add(key)
            exists = path.is_dir() if directory else path.is_file()
            if not exists:
                kind = "directory" if directory else "file"
                self.error("missing_file", source, "referenced {} does not exist: {}".format(kind, raw_path))
        if expected_hash is not None:
            hash_token = (str(path), str(expected_hash).lower())
            if hash_token in self.hashes_seen:
                return path
            self.hashes_seen.add(hash_token)
            self.hash_checks += 1
            if not path.is_file():
                return path
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                self.error("file_read", source, "cannot read {}: {}".format(raw_path, exc))
                return path
            if not isinstance(expected_hash, str) or not re.match(r"^[0-9A-Fa-f]{64}$", expected_hash):
                self.error("hash_format", source, "declared SHA-256 is not 64 hexadecimal characters")
            elif digest.lower() != expected_hash.lower():
                self.error(
                    "hash_mismatch",
                    source,
                    "SHA-256 mismatch for {}: expected {}, got {}".format(raw_path, expected_hash, digest),
                )
        return path

    def load_schemas(self):
        try:
            import jsonschema
        except ImportError as exc:
            self.error("dependency", "schemas", "jsonschema is required: {}".format(exc))
            return None

        found_paths = sorted(self.schemas_dir.glob("*.schema.json"))
        found_names = set(path.name for path in found_paths)
        if len(found_paths) != len(SCHEMA_FILES):
            self.error(
                "schema_count",
                str(self.schemas_dir),
                "expected 10 schema files, found {}".format(len(found_paths)),
            )
        for expected in SCHEMA_FILES:
            if expected not in found_names:
                self.error("schema_missing", expected, "required schema file is missing from {}".format(self.schemas_dir))
        if not found_paths:
            self.error("schema_missing", str(self.schemas_dir), "no *.schema.json files found")

        for path in found_paths:
            try:
                schema = read_json_file(path)
            except (OSError, ValueError) as exc:
                self.error("schema_parse", path.name, "cannot load schema: {}".format(exc))
                continue
            try:
                jsonschema.Draft7Validator.check_schema(schema)
                self.schema_check_count += 1
            except Exception as exc:
                self.error("invalid_schema", path.name, "Draft 7 check_schema failed: {}".format(exc))
                continue
            self.schemas[path.name] = schema
            self.schema_paths[path.name] = path

        # Register every schema by its declared $id. jsonschema 4.x uses
        # referencing.Registry; jsonschema 3.x uses its local RefResolver store.
        if "registry" in inspect.signature(jsonschema.Draft7Validator).parameters:
            try:
                from referencing import Registry, Resource

                resources = []
                for schema in self.schemas.values():
                    schema_id = schema.get("$id")
                    if schema_id:
                        resources.append((schema_id, Resource.from_contents(schema)))
                context = Registry().with_resources(resources)
                self.check_schema_references(context, "registry")
                return (jsonschema, context, "registry")
            except Exception as exc:
                self.error("schema_resolver", "schemas", "cannot build local referencing registry: {}".format(exc))
                return (jsonschema, None, "registry")

        try:
            from jsonschema import RefResolver

            store = {}
            for filename, schema in self.schemas.items():
                store[filename] = schema
                if schema.get("$id"):
                    store[schema["$id"]] = schema
            context = (RefResolver, store)
            self.check_schema_references(context, "resolver")
            return (jsonschema, context, "resolver")
        except Exception as exc:
            self.error("schema_resolver", "schemas", "cannot prepare local RefResolver store: {}".format(exc))
            return (jsonschema, None, "resolver")

    def check_schema_references(self, context, mode):
        for filename, schema in self.schemas.items():
            base_uri = schema.get("$id", "")
            for parts, node in walk(schema):
                if not isinstance(node, dict) or not isinstance(node.get("$ref"), str):
                    continue
                reference = node["$ref"]
                try:
                    if mode == "registry":
                        context.resolver(base_uri=base_uri).lookup(reference)
                    else:
                        resolver_class, store = context
                        resolver = resolver_class(base_uri=base_uri, referrer=schema, store=store)
                        resolver.resolve(reference)
                except Exception as exc:
                    self.error(
                        "schema_reference",
                        "{}:{}".format(filename, json_path(parts + ("$ref",))),
                        "cannot resolve local schema reference {!r}: {}".format(reference, exc),
                    )

    def validate_json(self, data, schema_name, source, resolver_context):
        if schema_name not in self.schemas:
            self.error("schema_missing", source, "schema is unavailable: {}".format(schema_name))
            return
        jsonschema, context, mode = resolver_context
        schema = self.schemas[schema_name]
        try:
            if mode == "registry":
                validator = jsonschema.Draft7Validator(schema, registry=context)
            else:
                resolver_class, store = context
                resolver = resolver_class(
                    base_uri=schema.get("$id", ""),
                    referrer=schema,
                    store=store,
                )
                validator = jsonschema.Draft7Validator(schema, resolver=resolver)
            validation_errors = sorted(
                validator.iter_errors(data),
                key=lambda item: (tuple(str(part) for part in item.absolute_path), item.message),
            )
            for issue in validation_errors:
                self.error(
                    "schema_validation",
                    "{}:{}".format(source, json_path(issue.absolute_path)),
                    "{} (validator: {})".format(issue.message, issue.validator or "unknown"),
                )
        except Exception as exc:
            self.error("schema_resolution", source, "schema validation could not resolve a local reference: {}".format(exc))

    def load_manifest_and_documents(self, resolver_context):
        manifest_path = self.spec_dir / "manifest.json"
        if not manifest_path.is_file():
            self.error("missing_file", "spec/manifest.json", "manifest file does not exist: {}".format(manifest_path))
            return
        try:
            self.manifest = read_json_file(manifest_path)
            self.json_files[manifest_path.resolve()] = self.manifest
        except (OSError, ValueError) as exc:
            self.error("json_parse", "spec/manifest.json", "cannot load manifest: {}".format(exc))
            return

        self.validate_json(self.manifest, "manifest.schema.json", "spec/manifest.json", resolver_context)
        if not isinstance(self.manifest, dict):
            self.error("manifest_shape", "spec/manifest.json", "manifest root must be an object")
            return

        documents = self.manifest.get("documents", {})
        if not isinstance(documents, dict):
            return
        for role, entry in documents.items():
            if not isinstance(entry, dict):
                continue
            relative_path = entry.get("path")
            schema_name = entry.get("schema")
            if not isinstance(relative_path, str):
                continue
            path = self.check_file(
                relative_path,
                "manifest.documents.{}.path".format(role),
                entry.get("sha256"),
            )
            if path is None or not path.is_file():
                continue
            try:
                data = read_json_file(path)
                self.documents[role] = data
                self.document_paths[role] = path
                self.json_files[path.resolve()] = data
            except (OSError, ValueError) as exc:
                self.error("json_parse", relative_path, "cannot load document: {}".format(exc))
                continue
            if isinstance(schema_name, str):
                self.validate_json(data, schema_name, relative_path, resolver_context)

        assets = self.manifest.get("assets", {})
        if isinstance(assets, dict):
            for name, relative_path in assets.items():
                if isinstance(relative_path, str):
                    self.check_file(
                        relative_path,
                        "manifest.assets.{}".format(name),
                        directory=name.endswith("_dir"),
                    )

        # The schema marks unresolved_items.path as a JSON Pointer, not a file.
        manifest_for_paths = dict(self.manifest)
        manifest_for_paths.pop("unresolved_items", None)
        manifest_for_paths.pop("documents", None)
        self.check_embedded_paths_and_hashes(manifest_for_paths, "manifest")
        for role, data in self.documents.items():
            self.check_embedded_paths_and_hashes(data, "documents.{}".format(role))

    def check_embedded_paths_and_hashes(self, data, source):
        for parts, node in walk(data):
            if not isinstance(node, dict):
                continue
            relative_path = node.get("path")
            if not isinstance(relative_path, str):
                continue
            expected_hash = node.get("sha256")
            self.check_file(
                relative_path,
                "{}:{}".format(source, json_path(parts + ("path",))),
                expected_hash if isinstance(expected_hash, str) else None,
            )
            if expected_hash is not None and not isinstance(expected_hash, str):
                self.error("hash_format", "{}:{}".format(source, json_path(parts + ("sha256",))), "declared SHA-256 must be a string")
        for parts, node in walk(data):
            if not isinstance(node, dict):
                continue
            trace_path = node.get("trace_path")
            if isinstance(trace_path, str):
                self.check_file(trace_path, "{}:{}".format(source, json_path(parts + ("trace_path",))))

    def load_extra_spec_json(self):
        if not self.spec_dir.is_dir():
            return
        for path in sorted(self.spec_dir.glob("*.json")):
            resolved = path.resolve()
            if resolved in self.json_files:
                continue
            try:
                self.json_files[resolved] = read_json_file(path)
            except (OSError, ValueError) as exc:
                self.error("json_parse", self.display_file(path), "cannot load spec JSON for coverage tally: {}".format(exc))

    def load_rom_manifest(self):
        assets = self.manifest.get("assets", {}) if isinstance(self.manifest, dict) else {}
        raw_path = assets.get("rom_manifest") if isinstance(assets, dict) else None
        if not isinstance(raw_path, str):
            provenance = self.manifest.get("provenance", {}) if isinstance(self.manifest, dict) else {}
            if isinstance(provenance, dict) and (provenance.get("rom_archive_sha256") or provenance.get("linear_program_rom_sha256")):
                self.warning("rom_provenance", "manifest.provenance", "ROM hashes are declared but assets.rom_manifest is unavailable")
            return
        path = self.resolve_path(raw_path)
        if not path.is_file():
            return
        try:
            self.rom_manifest = read_json_file(path)
        except (OSError, ValueError) as exc:
            self.error("json_parse", raw_path, "cannot load ROM manifest: {}".format(exc))
            return

        self.check_embedded_paths_and_hashes(self.rom_manifest, "rom_manifest")
        decoded_hashes = self.rom_manifest.get("decoded_asset_hashes", {}) if isinstance(self.rom_manifest, dict) else {}
        if isinstance(decoded_hashes, dict):
            for raw_asset_path, details in decoded_hashes.items():
                if isinstance(raw_asset_path, str) and isinstance(details, dict) and isinstance(details.get("sha256"), str):
                    self.check_file(
                        raw_asset_path,
                        "rom_manifest.decoded_asset_hashes.{}.sha256".format(raw_asset_path),
                        details["sha256"],
                    )
        program_rom = self.rom_manifest.get("program_rom", {}) if isinstance(self.rom_manifest, dict) else {}
        if isinstance(program_rom, dict):
            output = program_rom.get("output")
            digest = program_rom.get("sha256")
            if isinstance(output, str) and isinstance(digest, str):
                self.check_file(output, "rom_manifest.program_rom.sha256", digest)

        self.check_rom_provenance()

    def find_named_values(self, value, names):
        matches = []
        for parts, node in walk(value):
            if isinstance(node, dict):
                for key, child in node.items():
                    if key in names:
                        matches.append((json_path(parts + (key,)), child))
        return matches

    def hash_source_archive(self, source_path):
        if not isinstance(source_path, str) or not source_path:
            return None
        path = Path(source_path).expanduser()
        if path.is_file():
            try:
                return hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                return None
        if os.name == "nt":
            try:
                result = subprocess.run(
                    ["wsl", "--exec", "sha256sum", source_path],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                )
            except OSError:
                return None
            if result.returncode == 0:
                match = re.match(r"^([0-9A-Fa-f]{64})\s+", result.stdout)
                if match:
                    return match.group(1).lower()
        return None

    def check_rom_provenance(self):
        if not isinstance(self.manifest, dict):
            return
        provenance = self.manifest.get("provenance", {})
        if not isinstance(provenance, dict):
            return
        if not isinstance(self.rom_manifest, dict):
            if provenance.get("rom_archive_sha256") or provenance.get("linear_program_rom_sha256"):
                self.warning("rom_provenance", "manifest.provenance", "ROM hashes are declared but no readable ROM manifest is available for comparison")
            return

        archive_digest = provenance.get("rom_archive_sha256")
        archive_matches = self.find_named_values(
            self.rom_manifest,
            {"rom_archive_sha256", "source_archive_sha256", "archive_sha256"},
        )
        if isinstance(archive_digest, str):
            if archive_matches:
                for source, actual in archive_matches:
                    if isinstance(actual, str) and actual.lower() != archive_digest.lower():
                        self.error("rom_provenance", "manifest.provenance.rom_archive_sha256", "does not match {} ({})".format(source, actual))
            else:
                actual_archive_digest = self.hash_source_archive(self.rom_manifest.get("source_archive"))
                if actual_archive_digest is not None:
                    if actual_archive_digest.lower() != archive_digest.lower():
                        self.error(
                            "rom_provenance",
                            "manifest.provenance.rom_archive_sha256",
                            "does not match the source archive SHA-256 ({})".format(actual_archive_digest),
                        )
                else:
                    self.warning("rom_provenance", "manifest.provenance.rom_archive_sha256", "no matching archive digest is declared in the ROM manifest and the source archive is unavailable for comparison")

        linear_digest = provenance.get("linear_program_rom_sha256")
        program_rom = self.rom_manifest.get("program_rom", {})
        program_digest = program_rom.get("sha256") if isinstance(program_rom, dict) else None
        if isinstance(linear_digest, str):
            if isinstance(program_digest, str):
                if linear_digest.lower() != program_digest.lower():
                    self.error("rom_provenance", "manifest.provenance.linear_program_rom_sha256", "does not match ROM manifest program_rom.sha256 ({})".format(program_digest))
            else:
                self.warning("rom_provenance", "manifest.provenance.linear_program_rom_sha256", "ROM manifest does not declare program_rom.sha256 for comparison")

    def get_ram_ranges(self):
        hardware = self.documents.get("hardware", {})
        memory_map = hardware.get("memory_map", []) if isinstance(hardware, dict) else []
        ranges = []
        if isinstance(memory_map, list):
            for region in memory_map:
                if not isinstance(region, dict) or region.get("kind") not in RAM_KINDS:
                    continue
                bounds = region.get("range", {})
                start = parse_hex_address(bounds.get("start")) if isinstance(bounds, dict) else None
                end = parse_hex_address(bounds.get("end")) if isinstance(bounds, dict) else None
                if start is not None and end is not None and start <= end:
                    ranges.append((start, end, region.get("id", "RAM region")))
        return ranges

    def check_addresses(self):
        ram_ranges = self.get_ram_ranges()
        hardware = self.documents.get("hardware", {})
        cpus = hardware.get("cpus", []) if isinstance(hardware, dict) else []
        address_bits = {
            cpu.get("id"): cpu.get("address_bits", 16)
            for cpu in cpus
            if isinstance(cpu, dict) and isinstance(cpu.get("id"), str)
        } if isinstance(cpus, list) else {}
        memory_map = hardware.get("memory_map", []) if isinstance(hardware, dict) else []
        if isinstance(memory_map, list):
            for index, region in enumerate(memory_map):
                if not isinstance(region, dict):
                    continue
                bounds = region.get("range", {})
                if not isinstance(bounds, dict):
                    continue
                start = parse_hex_address(bounds.get("start"))
                end = parse_hex_address(bounds.get("end"))
                if start is None or end is None:
                    continue
                self.address_checks += 2
                cpu_id = region.get("cpu_id")
                bits = address_bits.get(cpu_id, 16)
                if not isinstance(bits, int) or isinstance(bits, bool) or bits < 1:
                    bits = 16
                maximum = (1 << bits) - 1
                source = "documents.hardware:$.memory_map[{}].range".format(index)
                if start < 0 or end < start or end > maximum:
                    self.error(
                        "hardware_address_range",
                        source,
                        "hardware range {}-{} is invalid for a {}-bit CPU address space".format(
                            bounds.get("start"), bounds.get("end"), bits
                        ),
                    )
                if region.get("kind") == "rom" and (start < 0 or end > 0x3FFF):
                    self.error(
                        "rom_address_range",
                        source,
                        "program ROM range {}-{} is outside 0x0000-0x3FFF".format(
                            bounds.get("start"), bounds.get("end")
                        ),
                    )
        for file_path, data in self.json_files.items():
            source = self.display_file(file_path)
            for parts, node in walk(data):
                if not isinstance(node, dict):
                    continue
                if "evidence" in node and isinstance(node.get("evidence"), dict):
                    evidence = node["evidence"]
                    addresses = evidence.get("rom_addresses", [])
                    if isinstance(addresses, list):
                        for index, raw_address in enumerate(addresses):
                            address = parse_hex_address(raw_address)
                            if address is None:
                                continue
                            self.address_checks += 1
                            if address < 0 or address > 0x3FFF:
                                self.error(
                                    "rom_address_range",
                                    "{}:{}".format(source, json_path(parts + ("evidence", "rom_addresses", index))),
                                    "ROM evidence address {} is outside 0x0000-0x3FFF".format(raw_address),
                                )
                ram_addresses = node.get("ram_addresses")
                if isinstance(ram_addresses, list):
                    for index, raw_address in enumerate(ram_addresses):
                        address = parse_hex_address(raw_address)
                        if address is None:
                            continue
                        self.address_checks += 1
                        if not any(start <= address <= end for start, end, _ in ram_ranges):
                            allowed = ", ".join("{}={:#06x}-{:#06x}".format(name, start, end) for start, end, name in ram_ranges)
                            self.error(
                                "ram_address_range",
                                "{}:{}".format(source, json_path(parts + ("ram_addresses", index))),
                                "RAM address {} does not fall in a declared hardware RAM range{}".format(
                                    raw_address,
                                    (": " + allowed) if allowed else " (no usable RAM ranges declared)",
                                ),
                            )

    def check_references(self):
        flow = self.documents.get("flow", {})
        screens_doc = self.documents.get("screens", {})
        audio = self.documents.get("audio", {})
        mazes_doc = self.documents.get("mazes", {})

        state_ids = set()
        states = flow.get("states", {}) if isinstance(flow, dict) else {}
        if isinstance(states, dict):
            state_ids.update(str(key) for key in states)
            for state in states.values():
                if isinstance(state, dict) and isinstance(state.get("id"), str):
                    state_ids.add(state["id"])

        screen_map = screens_doc.get("screens", {}) if isinstance(screens_doc, dict) else {}
        screen_ids = set(str(key) for key in screen_map) if isinstance(screen_map, dict) else set()
        if isinstance(screen_map, dict):
            for screen in screen_map.values():
                if isinstance(screen, dict) and isinstance(screen.get("id"), str):
                    screen_ids.add(screen["id"])

        cue_ids = set()
        cues = audio.get("cues", []) if isinstance(audio, dict) else []
        if isinstance(cues, list):
            cue_ids.update(cue.get("id") for cue in cues if isinstance(cue, dict) and isinstance(cue.get("id"), str))

        maze_records = mazes_doc.get("mazes", []) if isinstance(mazes_doc, dict) else []
        maze_ids = set()
        if isinstance(maze_records, list):
            maze_ids.update(maze.get("id") for maze in maze_records if isinstance(maze, dict) and isinstance(maze.get("id"), str))

        for role, data in self.documents.items():
            source = "documents.{}".format(role)
            for parts, node in walk(data):
                if not isinstance(node, dict):
                    continue
                screen_id = static_operand(node.get("screen_id"))
                if isinstance(screen_id, str) and screen_id not in screen_ids:
                    self.error("screen_reference", "{}:{}".format(source, json_path(parts + ("screen_id",))), "unknown screen_id {!r}".format(screen_id))
                state_id = static_operand(node.get("state_id"))
                if isinstance(state_id, str) and state_id not in state_ids:
                    self.error("state_reference", "{}:{}".format(source, json_path(parts + ("state_id",))), "unknown state_id {!r}".format(state_id))
                if role in ("flow", "events-animations", "options-debug"):
                    for cue_key in ("audio_cues", "cue_id", "audio_cue_id", "audio_cue"):
                        if cue_key not in node:
                            continue
                        raw_cues = node[cue_key]
                        if isinstance(raw_cues, str):
                            values = [raw_cues]
                        elif isinstance(raw_cues, dict):
                            resolved_cue = static_operand(raw_cues)
                            values = [resolved_cue] if isinstance(resolved_cue, str) else []
                        elif isinstance(raw_cues, list):
                            values = [static_operand(item) for item in raw_cues]
                        else:
                            values = []
                        for index, cue_id in enumerate(values):
                            if isinstance(cue_id, str) and cue_id not in cue_ids:
                                suffix = (cue_key, index) if isinstance(raw_cues, list) else (cue_key,)
                                self.error("audio_reference", "{}:{}".format(source, json_path(parts + suffix)), "unknown audio cue ID {!r}".format(cue_id))
                if role in ("mazes", "mechanics") and isinstance(node.get("maze_id"), str):
                    if node["maze_id"] not in maze_ids:
                        self.error("maze_reference", "{}:{}".format(source, json_path(parts + ("maze_id",))), "unknown maze_id {!r}".format(node["maze_id"]))

        if isinstance(flow, dict):
            initial_state = flow.get("initial_state")
            if isinstance(initial_state, str) and initial_state not in state_ids:
                self.error("state_reference", "documents.flow:$.initial_state", "unknown initial_state {!r}".format(initial_state))
            for parts, node in walk(flow):
                if not isinstance(node, dict):
                    continue
                if "target_state" in node and isinstance(node["target_state"], str) and node["target_state"] not in state_ids:
                    self.error("state_reference", "documents.flow:{}".format(json_path(parts + ("target_state",))), "unknown transition target_state {!r}".format(node["target_state"]))
        self.check_asset_indices()

    def asset_index_catalog(self, kind, referenced):
        assets = self.manifest.get("assets", {}) if isinstance(self.manifest, dict) else {}
        key = "sprites" if kind == "sprite" else "tiles"
        raw_path = assets.get(key) if isinstance(assets, dict) else None
        if not isinstance(raw_path, str):
            raw_path = "assets/arcade/{}.json".format(key)
        path = self.resolve_path(raw_path)
        if not path.is_file():
            if referenced:
                self.error("asset_index_source", "manifest.assets.{}".format(key), "cannot check {} indices because the JSON catalog is missing: {}".format(kind, raw_path))
            return None, {}
        try:
            catalog = read_json_file(path)
        except (OSError, ValueError) as exc:
            self.error("asset_index_source", raw_path, "cannot parse {} catalog: {}".format(kind, exc))
            return None, {}
        records = None
        if isinstance(catalog, dict):
            for list_key in ("sprites", "tiles"):
                candidate = catalog.get(list_key)
                if isinstance(candidate, list):
                    records = candidate
                    break
        indices = set()
        aliases = {}
        if isinstance(records, list):
            for record in records:
                if not isinstance(record, dict):
                    continue
                index = record.get("index", record.get("id"))
                if isinstance(index, int) and not isinstance(index, bool):
                    indices.add(index)
                    for alias_key in ("id", "name", "symbol", "label"):
                        alias = record.get(alias_key)
                        if isinstance(alias, str):
                            aliases[alias] = index
                elif isinstance(index, str) and index.isdigit():
                    indices.add(int(index))
                    aliases[index] = int(index)
        return indices if indices else None, aliases

    def check_asset_indices(self):
        references = {"sprite": [], "tile": []}
        for role in ("events-animations", "screens", "mazes"):
            data = self.documents.get(role)
            if data is None:
                continue
            for parts, node in walk(data):
                if not isinstance(node, dict):
                    continue
                if "sprite_id" in node:
                    value = static_operand(node["sprite_id"])
                    if value is not None:
                        references["sprite"].append((role, parts + ("sprite_id",), value))
                if "tile_id" in node:
                    value = static_operand(node["tile_id"])
                    if value is not None:
                        references["tile"].append((role, parts + ("tile_id",), value))
                if "asset_tile_id" in node:
                    value = static_operand(node["asset_tile_id"])
                    if value is not None:
                        references["tile"].append((role, parts + ("asset_tile_id",), value))
                for key in ("tile_indices", "sprite_ids", "tile_ids"):
                    value = node.get(key)
                    if isinstance(value, list):
                        which = "sprite" if key == "sprite_ids" else "tile"
                        for index, item in enumerate(value):
                            item = static_operand(item)
                            if item is not None:
                                references[which].append((role, parts + (key, index), item))

        catalogs = {}
        for kind, refs in references.items():
            if not refs:
                catalogs[kind] = (None, {})
                continue
            catalogs[kind] = self.asset_index_catalog(kind, bool(refs))
            asset_indices, aliases = catalogs[kind]
            low, high = (0, 63) if kind == "sprite" else (0, 255)
            for role, parts, value in refs:
                display = "documents.{}:{}".format(role, json_path(parts))
                numeric = None
                if isinstance(value, int) and not isinstance(value, bool):
                    numeric = value
                elif isinstance(value, str):
                    if value.isdigit():
                        numeric = int(value)
                    elif value in aliases:
                        numeric = aliases[value]
                if numeric is None:
                    self.error("asset_index", display, "{} index {!r} is not a numeric index or a catalog identifier".format(kind, value))
                elif numeric < low or numeric > high:
                    self.error("asset_index_range", display, "{} index {} is outside {}..{}".format(kind, numeric, low, high))
                elif asset_indices is not None and numeric not in asset_indices:
                    self.error("asset_index_missing", display, "{} index {} is not present in the asset catalog".format(kind, numeric))

    def check_evidence_coverage(self):
        counts = dict((status, 0) for status in EVIDENCE_STATUSES)
        total = 0
        # The declared summary covers the eight source documents listed by the
        # manifest. Manifest-level unresolved_items summarize those records and
        # are not themselves source evidence records.
        for data in self.documents.values():
            for parts, node in walk(data):
                if not isinstance(node, dict):
                    continue
                evidence = node.get("evidence")
                if isinstance(evidence, dict) and isinstance(evidence.get("status"), str):
                    status = evidence["status"]
                    total += 1
                    if status in counts:
                        counts[status] += 1
        summary = self.manifest.get("evidence_summary", {}) if isinstance(self.manifest, dict) else {}
        if isinstance(summary, dict):
            for status in EVIDENCE_STATUSES:
                declared = summary.get(status)
                if isinstance(declared, int) and not isinstance(declared, bool) and declared != counts[status]:
                    self.error(
                        "coverage_mismatch",
                        "manifest.evidence_summary.{}".format(status),
                        "manifest declares {}, but {} evidence records have status {!r} across the eight manifest documents".format(
                            declared, counts[status], status
                        ),
                    )
        return {"evidence_counts": counts, "total_evidence_records": total}

    def run(self):
        resolver_context = self.load_schemas()
        if resolver_context is not None:
            self.load_manifest_and_documents(resolver_context)
        self.load_rom_manifest()
        self.load_extra_spec_json()
        self.check_references()
        self.check_addresses()
        coverage = self.check_evidence_coverage()
        return {
            "status": "ok" if not self.errors else "error",
            "checks": {
                "schemas_checked": self.schema_check_count,
                "documents_loaded": len(self.documents),
                "files_checked": len(self.files_seen),
                "local_evidence_skipped": len(self.skipped),
                "sha256_checks": self.hash_checks,
                "addresses_checked": self.address_checks,
            },
            "coverage": coverage,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def markdown_report(summary):
    lines = [
        "# Arcade extraction validation report",
        "",
        "Status: **{}**".format(summary["status"]),
        "",
        "## Checks",
        "",
        "- Schemas checked: {}".format(summary["checks"]["schemas_checked"]),
        "- Documents loaded: {}".format(summary["checks"]["documents_loaded"]),
        "- Local evidence paths skipped: {}".format(summary["checks"]["local_evidence_skipped"]),
        "- Files checked: {}".format(summary["checks"]["files_checked"]),
        "- SHA-256 checks: {}".format(summary["checks"]["sha256_checks"]),
        "- Addresses checked: {}".format(summary["checks"]["addresses_checked"]),
        "",
        "## Evidence coverage",
        "",
        "| Status | Count |",
        "| --- | ---: |",
    ]
    for status, count in summary["coverage"]["evidence_counts"].items():
        lines.append("| {} | {} |".format(status, count))
    lines.extend(["", "Total evidence records: {}".format(summary["coverage"]["total_evidence_records"]), ""])
    for title, key in (("Errors", "errors"), ("Warnings", "warnings")):
        lines.extend(["## {} ({})".format(title, len(summary[key])), ""])
        if summary[key]:
            for item in summary[key]:
                lines.append("- `{}` at `{}`: {}".format(item["category"], item["path"], item["message"]))
        else:
            lines.append("None.")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    script_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Validate an arcade-extraction-v1 extraction bundle.")
    parser.add_argument("--spec-dir", default=str(script_root / "spec"), help="directory containing manifest.json (default: %(default)s)")
    parser.add_argument("--schemas-dir", default=str(script_root / "schemas"), help="directory containing the 10 Draft 7 schemas")
    parser.add_argument("--report-out", help="optional report path; .json writes JSON, other suffixes write Markdown")
    parser.add_argument("--repository", action="store_true",
                        help="check distributed files only, excluding build/nrallyx-re evidence")
    arguments = parser.parse_args(argv)

    validator = ExtractionValidator(arguments.spec_dir, arguments.schemas_dir, arguments.repository)
    summary = validator.run()
    output = json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=False)
    if arguments.report_out:
        report_path = Path(arguments.report_out).expanduser()
        if not report_path.is_absolute():
            report_path = Path.cwd() / report_path
        try:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            if report_path.suffix.lower() == ".json":
                with report_path.open("w", encoding="utf-8", newline="\n") as report_file:
                    report_file.write(output + "\n")
            else:
                with report_path.open("w", encoding="utf-8", newline="\n") as report_file:
                    report_file.write(markdown_report(summary))
        except OSError as exc:
            summary["status"] = "error"
            summary["errors"].append({
                "category": "report_write",
                "path": str(report_path),
                "message": "could not write report: {}".format(exc),
            })
            output = json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=False)
    print(output)
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
