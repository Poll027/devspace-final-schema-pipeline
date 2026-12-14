#!/usr/bin/env python3
"""Check finished tile lessons against the concept prerequisites in their glossary bundles. Read-only.

    python3 check_prerequisites.py batches [--path data_analyst]

Reads every batch's inputs/path_glossary_bundle.json and tile_lessons/*.json. A tile that appears in several
batches (canary reruns) is checked once, using the last batch by name. Exit 1 on any ERROR.

ERROR   a lesson teaches a concept that has no bundle; a bundle no lesson teaches; a prerequisite that is unknown
        or taught by no lesson; a prerequisite taught in a LATER lesson than the concept needing it; a prerequisite
        cycle; a tile missing from tile_order (or listed without a lesson); next_tile_id that disagrees with
        tile_order.
WARN    a lesson's teaching text names a concept taught in a later lesson (outside "up next" blocks). A heuristic on
        concept names: a name shared with a concept taught in the same or an earlier lesson is skipped.

Prerequisite order is judged against tile_order, the same order the player walks.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

PRIVATE_KEYS = {"grading", "feedback", "lineage", "source", "measures", "anchors"}


def load_batches(batches_dir):
    """{path_id: {"bundles", "names", "order", "lessons", "copies"}}"""
    paths = collections.defaultdict(
        lambda: {"bundles": {}, "names": {}, "order": [], "lessons": {}, "copies": collections.Counter()}
    )
    for batch in sorted(Path(batches_dir).iterdir()):
        glossary = batch / "inputs" / "path_glossary_bundle.json"
        if glossary.exists():
            data = json.loads(glossary.read_text())
            path = paths[data["path_id"]]
            for bundle in data["bundles"]:
                path["bundles"][bundle["context"]["concept_id"]] = bundle["context"]
            path["names"].update(data.get("names", {}))
            if len(data.get("tile_order", [])) > len(path["order"]):
                path["order"] = data["tile_order"]
        for file in sorted((batch / "tile_lessons").glob("*.json")) if (batch / "tile_lessons").is_dir() else []:
            lesson = json.loads(file.read_text())
            path = paths[lesson["path_id"]]
            path["lessons"][lesson["tile_id"]] = lesson
            path["copies"][lesson["tile_id"]] += 1
    return paths


def texts(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for k, v in value.items() if k not in PRIVATE_KEYS for t in texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in texts(v)]
    return []


def name_phrase(name):
    """'Distribution shape (skewness, symmetry)' -> 'distribution shape'"""
    return re.split(r"\s*[(—:-]", name, maxsplit=1)[0].strip().lower()


def check(path):
    """Return (errors, warnings) for one path's data from load_batches."""
    errors, warnings = [], []
    bundles, lessons, order = path["bundles"], path["lessons"], path["order"]
    position = {tile: i for i, tile in enumerate(order)}

    for tile in lessons:
        if tile not in position:
            errors.append(f"lesson {tile} is not in tile_order")
    for tile in order:
        if tile not in lessons:
            errors.append(f"tile_order lists {tile} but no lesson exists")
    for tile, lesson in lessons.items():
        if tile in position:
            nxt = order[position[tile] + 1] if position[tile] + 1 < len(order) else None
            if lesson["completion"].get("next_tile_id") != nxt:
                errors.append(f"{tile}: next_tile_id is {lesson['completion'].get('next_tile_id')!r}, tile_order says {nxt!r}")

    taught = collections.defaultdict(list)  # concept -> tiles
    for tile, lesson in lessons.items():
        for concept in lesson["concept_ids"]:
            taught[concept].append(tile)
            if concept not in bundles:
                errors.append(f"{tile} teaches {concept}, which has no glossary bundle")
    where = lambda concept: min(position.get(t, len(order)) for t in taught[concept])  # noqa: E731

    for concept, context in bundles.items():
        if concept not in taught:
            errors.append(f"{concept} has a bundle but no lesson teaches it")
            continue
        for pre in context["prerequisites"]:
            if pre not in bundles:
                errors.append(f"{concept}: prerequisite {pre} is not a known concept")
            elif pre not in taught:
                errors.append(f"{concept}: prerequisite {pre} is taught by no lesson")
            elif where(pre) > where(concept):
                errors.append(
                    f"{concept} (lesson #{where(concept) + 1}) needs {pre}, taught later (lesson #{where(pre) + 1})"
                )

    state = {}

    def visit(node, trail):
        state[node] = 1
        for pre in bundles.get(node, {}).get("prerequisites", []):
            if state.get(pre) == 1:
                errors.append("prerequisite cycle: " + " -> ".join(trail + [node, pre]))
            elif pre not in state:
                visit(pre, trail + [node])
        state[node] = 2

    for concept in bundles:
        if concept not in state:
            visit(concept, [])

    by_phrase = collections.defaultdict(set)
    for concept, name in path["names"].items():
        if concept in taught and len(name_phrase(name)) >= 14:
            by_phrase[name_phrase(name)].add(concept)
    for tile, lesson in lessons.items():
        if tile not in position:
            continue
        body = " ".join(
            t
            for step in lesson["steps"]
            for block in step.get("blocks", [])
            if block.get("type") != "up_next"
            for t in texts(block)
        ).lower()
        for phrase, concepts in sorted(by_phrase.items()):
            # Only when every concept with this name is taught after this lesson.
            if phrase in body and all(where(c) > position[tile] for c in concepts):
                warnings.append(f"{tile} (#{position[tile] + 1}) names {phrase!r}, taught in a later lesson")
    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batches_dir")
    parser.add_argument("--path", help="check only this path_id")
    args = parser.parse_args()
    paths = load_batches(args.batches_dir)
    failed = False
    for path_id, path in sorted(paths.items()):
        if args.path and path_id != args.path:
            continue
        errors, warnings = check(path)
        repeated = sorted(t for t, n in path["copies"].items() if n > 1)
        print(f"{path_id}: {len(path['lessons'])} lessons, {len(path['bundles'])} concepts, "
              f"{sum(len(c['prerequisites']) for c in path['bundles'].values())} prerequisite links")
        if repeated:
            print(f"  note: {len(repeated)} tile(s) appear in more than one batch; the last was checked: {', '.join(repeated)}")
        for line in errors:
            print("  ERROR", line)
        for line in warnings:
            print("  WARN ", line)
        failed |= bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
