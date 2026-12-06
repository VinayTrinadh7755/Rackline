import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from rackline.extraction.schema import BOLExtraction


@dataclass(frozen=True)
class ExtractionResult:
    evidence: BOLExtraction
    model: str
    latency_ms: int
    raw_response: dict

    @property
    def fields(self):
        return {name: field["value"] for name, field in self.evidence.model_dump().items()}

    @property
    def confidences(self):
        return {name: field["confidence"] for name, field in self.evidence.model_dump().items()}

    @property
    def corrections(self):
        return {name: field["was_corrected"] for name, field in self.evidence.model_dump().items()}


class ExtractionProvider(ABC):
    name: str

    @abstractmethod
    def extract(self, image_bytes: bytes, doc_sha256: str) -> ExtractionResult:
        raise NotImplementedError


def bol_prompt():
    return (Path(__file__).parents[1] / "prompts" / "bol.txt").read_text(encoding="utf-8")


def write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        json.dump(data, out, indent=2)
        out.write("\n")
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def record(folder: Path, sha256: str, provider: str, result: ExtractionResult):
    write_json(folder / f"{sha256}.{provider}.json", {
        "sha256": sha256, "provider": provider, "model": result.model, "latency_ms": result.latency_ms,
        "evidence": result.evidence.model_dump(mode="json"), "raw_response": result.raw_response,
    })
