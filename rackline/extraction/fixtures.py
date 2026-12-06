"""Prepare labeled synthetic replay inputs for the demonstration pipeline."""

import json
from decimal import Decimal

from rackline.extraction.providers.base import ExtractionResult, record, write_json
from rackline.extraction.schema import BOLExtraction
from rackline.extraction.transcribe import voice_cassette


def write_fixture_cassettes(root, truth):
    folder = root / "cassettes"
    for document in truth["bols"]:
        fields = document["fields"]
        bol = fields["bol_number"]
        evidence = {name: {"value": value, "confidence": .98, "was_corrected": False}
                    for name, value in fields.items()}
        for name in document["was_corrected"]:
            evidence[name] |= {"confidence": .88, "was_corrected": True}
        if bol == truth["review_examples"]["low_confidence"]:
            evidence["net_gallons"]["confidence"] = .73
        if bol == truth["review_examples"]["misread_net"]:
            evidence["net_gallons"] |= {
                "value": str(Decimal(fields["net_gallons"]) - Decimal("104.52")), "confidence": .79,
            }
        result = ExtractionResult(BOLExtraction.model_validate(evidence), "synthetic-fixture-v1", 0,
                                  {"origin": "hand-authored simulation from generated ground truth",
                                   "fixture_bol": bol})
        record(folder, document["sha256"], "fixture", result)
    for voice in truth["voicemails"]:
        script = root / "generated" / "voice" / f'{voice["stem"]}.txt'
        payload = {
            "transcript": voice["transcript"],
            "details": {key: voice[key] for key in ("intent", "bol_number", "gallons_mentioned")},
        }
        write_json(voice_cassette(folder, script, "fixture"), payload)


def prepare_fixture_replay(root, truth):
    # PNG encoders and PDF rasterizers can differ across platforms. Synthetic
    # fixtures can be built for those render hashes. Live recordings are never aliased.
    folder = root / "cassettes"
    if any(not (folder / f'{doc["sha256"]}.fixture.json').exists() for doc in truth["bols"]):
        write_fixture_cassettes(root, truth)


if __name__ == "__main__":
    from rackline.config import get_settings

    root = get_settings().data_dir
    truth = json.loads((root / "fixtures" / "ground_truth.json").read_text(encoding="utf-8"))
    write_fixture_cassettes(root, truth)
