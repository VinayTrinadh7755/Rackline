from argparse import ArgumentParser
from collections import Counter
from json import loads
from pathlib import Path

from sqlalchemy import select

from rackline.config import get_settings
from rackline.db import SessionLocal, init_db
from rackline.extraction.compare import equal_field
from rackline.extraction.fixtures import prepare_fixture_replay
from rackline.extraction.providers import get_provider
from rackline.models import Extraction
from rackline.services.accept import accept
from rackline.services.fixtures import load_fixtures
from rackline.services.pipeline import ingest


def extraction_report(extractions, truth):
    counts, totals = Counter(), Counter()
    misses = []
    for extraction, document in zip(extractions, truth["bols"], strict=True):
        for name, expected in document["fields"].items():
            actual = extraction.fields_json.get(name)
            totals[name] += 1
            if equal_field(name, actual, expected):
                counts[name] += 1
            else:
                misses.append((document["filename"], name, actual, expected))
    print(f'{"Field":24} {"Matching":>10} {"Total":>8} {"Accuracy":>10}')
    for name, total in totals.items():
        print(f"{name:24} {counts[name]:10} {total:8} {counts[name] / total:10.2%}")
    for filename, name, actual, expected in misses:
        print(f"{filename} | {name}: extracted {actual!r}, ground truth {expected!r}")
    matches, total = sum(counts.values()), sum(totals.values())
    print(f"Overall: {matches}/{total} fields ({matches / total:.2%})")
    return matches, total


def read_truth(data_dir):
    return loads((data_dir / "fixtures" / "ground_truth.json").read_text(encoding="utf-8"))


def extract_dataset(db, settings, truth, *, promote):
    root = settings.data_dir
    if settings.extraction_provider == "replay" and settings.replay_source == "fixture":
        prepare_fixture_replay(root, truth)
    provider = get_provider(settings)
    extractions = [ingest(db, root / "generated" / "bols" / document["filename"], provider, root)
                   for document in truth["bols"]]
    if promote:
        for extraction in extractions:
            accept(db, extraction)
    return extractions


def main():
    parser = ArgumentParser(description="Run Rackline ledger operations")
    commands = parser.add_subparsers(dest="command", required=True)
    extraction = commands.add_parser("extract", help="Extract document evidence")
    source = extraction.add_mutually_exclusive_group(required=True)
    source.add_argument("--all", action="store_true")
    source.add_argument("--file", type=Path)
    acceptance = commands.add_parser("accept", help="Accept an extraction as a load")
    acceptance.add_argument("extraction_id", type=int)
    acceptance.add_argument("--reviewer", required=True)
    args = parser.parse_args()

    settings = get_settings()
    init_db()
    try:
        with SessionLocal.begin() as db:
            load_fixtures(db, settings.data_dir / "fixtures")
            if args.command == "accept":
                evidence = db.scalar(select(Extraction).where(Extraction.id == args.extraction_id))
                if evidence is None:
                    raise ValueError("Extraction does not exist")
                load = accept(db, evidence, actor=args.reviewer)
                print(f"Accepted BOL {load.bol_number}")
            elif args.all:
                truth = read_truth(settings.data_dir)
                extraction_report(extract_dataset(db, settings, truth, promote=False), truth)
            else:
                result = ingest(db, args.file, get_provider(settings), settings.data_dir)
                print(f"Stored extraction {result.id} ({result.provider})")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Rackline: {exc}\n")


if __name__ == "__main__":
    main()
