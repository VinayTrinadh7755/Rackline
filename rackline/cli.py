from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from rackline.config import get_settings
from rackline.db import SessionLocal, init_db
from rackline.extraction.compare import equal_field
from rackline.extraction.providers import get_provider
from rackline.extraction.transcribe import ReplayTranscriber, WhisperTranscriber
from rackline.models import Extraction
from rackline.services.accept import accept
from rackline.services.dataset import extract_dataset, read_truth
from rackline.services.demo import run_demo
from rackline.services.fixtures import load_fixtures
from rackline.services.pipeline import ingest
from rackline.services.reconcile import lock_writes, parse_invoice, reconcile_invoice
from rackline.services.voice import save_voice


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


def show_demo(truth, extractions, result):
    extraction_report(extractions, truth)
    print(f'\n{"Disposition":25} {"Actual":>6} {"Expected":>9}')
    for state, expected in truth["dispositions"].items():
        print(f"{state:25} {result.counts[state]:6} {expected:9}")
    print(f"Planted defect detection: {result.detected}/{result.expected} ({result.detected / result.expected:.0%})")
    print(f"False flags on 12 negative controls: {result.controls_flagged}")
    print(f"Additional critical findings in the scripted extraction-error scenario: {result.extra_critical_findings}")
    for invoice, bol, rule in result.missed:
        print(f"Missed {rule}: {invoice}, BOL {bol}")
    return not (result.missed or result.controls_flagged or result.counts != truth["dispositions"])


def main():
    parser = ArgumentParser(description="Run Rackline ledger operations")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Seed and validate the complete keyless demo")
    extraction = commands.add_parser("extract", help="Extract document evidence")
    source = extraction.add_mutually_exclusive_group(required=True)
    source.add_argument("--all", action="store_true")
    source.add_argument("--file", type=Path)
    extraction.add_argument("--promote", action="store_true", help="Automatically accept high-confidence evidence")
    acceptance = commands.add_parser("accept", help="Accept an extraction as a load")
    acceptance.add_argument("extraction_id", type=int)
    acceptance.add_argument("--reviewer", required=True)
    reconciliation = commands.add_parser("reconcile", help="Reconcile an invoice CSV")
    reconciliation.add_argument("invoice", type=Path)
    transcription = commands.add_parser("transcribe", help="Record a voicemail and its typed intent")
    transcription.add_argument("source", type=Path)
    transcription.add_argument("--live", action="store_true", help="Use Whisper and the intent model")
    args = parser.parse_args()

    settings = get_settings()
    init_db()
    try:
        if args.command == "demo":
            truth, extractions, result = run_demo(settings, SessionLocal)
            if not show_demo(truth, extractions, result):
                parser.exit(1, "Rackline: demo reconciliation did not match ground truth\n")
            return
        with SessionLocal.begin() as db:
            lock_writes(db)
            load_fixtures(db, settings.data_dir / "fixtures")
            if args.command == "accept":
                evidence = db.get(Extraction, args.extraction_id)
                if evidence is None or not args.reviewer.strip():
                    raise ValueError("An existing extraction and a named reviewer are required")
                load = accept(db, evidence, actor=args.reviewer.strip())
                print(f"Accepted BOL {load.bol_number}")
            elif args.command == "reconcile":
                invoice = reconcile_invoice(db, parse_invoice(args.invoice))
                print(f"Reconciled {invoice.invoice_number}")
            elif args.command == "transcribe":
                provider = WhisperTranscriber(settings) if args.live else ReplayTranscriber(
                    settings.data_dir / "cassettes", "openai" if args.source.suffix.lower() != ".txt" else "fixture",
                )
                note = save_voice(db, args.source, provider)
                print(f"{note.intent} | BOL {note.bol_number or 'unidentified'} | {note.transcript}")
            elif args.all:
                truth = read_truth(settings.data_dir)
                extraction_report(extract_dataset(db, settings, truth, promote=args.promote), truth)
            else:
                evidence = ingest(db, args.file, get_provider(settings), settings.data_dir)
                if args.promote:
                    accept(db, evidence)
                print(f"Stored extraction {evidence.id} ({evidence.provider})")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Rackline: {exc}\n")


if __name__ == "__main__":
    main()
