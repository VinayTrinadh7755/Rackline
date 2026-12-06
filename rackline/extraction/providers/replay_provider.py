import json

from rackline.extraction.schema import BOLExtraction

from .base import ExtractionProvider, ExtractionResult


class ReplayProvider(ExtractionProvider):
    name = "replay"

    def __init__(self, folder, source="fixture"):
        self.folder = folder
        self.source = source

    def extract(self, image_bytes, doc_sha256):
        path = self.folder / f"{doc_sha256}.{self.source}.json"
        try:
            cassette = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                f"Missing replay cassette: {path}. Run extract once with a live provider "
                "and select that provider with REPLAY_SOURCE."
            ) from exc
        if cassette["sha256"] != doc_sha256 or cassette["provider"] != self.source:
            raise ValueError(f"Cassette identity mismatch: {path}")
        return ExtractionResult(BOLExtraction.model_validate(cassette["evidence"]), cassette["model"],
                                cassette["latency_ms"], cassette["raw_response"])
