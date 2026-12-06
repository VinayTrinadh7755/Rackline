import hashlib
import json
from pathlib import Path
from typing import Literal

from openai import OpenAI

from rackline.extraction.providers.base import write_json
from rackline.extraction.schema import StrictModel


class VoiceIntent(StrictModel):
    intent: Literal["SHORT_DELIVERY", "PAPERWORK_CORRECTION", "TEMPERATURE_CHECK", "OTHER"]
    bol_number: str | None
    gallons_mentioned: str | None


class VoiceResult(StrictModel):
    transcript: str
    details: VoiceIntent


def voice_cassette(folder, audio, source):
    return folder / f"{hashlib.sha256(audio.read_bytes()).hexdigest()}.voice.{source}.json"


class ReplayTranscriber:
    def __init__(self, folder, source="fixture"):
        self.folder = folder
        self.source = source

    def transcribe(self, audio: Path) -> VoiceResult:
        path = voice_cassette(self.folder, audio, self.source)
        try:
            return VoiceResult.model_validate_json(path.read_bytes())
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Missing voice cassette: {path}. Record it once with Whisper.") from exc


class WhisperTranscriber:
    def __init__(self, settings):
        if settings.openai_api_key is None:
            raise ValueError("OPENAI_API_KEY is required for live Whisper transcription")
        self.client = OpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=60)
        self.folder = settings.data_dir / "cassettes"
        self.model = settings.openai_model

    def transcribe(self, audio: Path) -> VoiceResult:
        with audio.open("rb") as stream:
            transcript = self.client.audio.transcriptions.create(model="whisper-1", file=stream).text
        prompt = (Path(__file__).parent / "prompts" / "voice.txt").read_text(encoding="utf-8")
        response = self.client.responses.parse(
            model=self.model, instructions=prompt, input=transcript, text_format=VoiceIntent,
        )
        if response.output_parsed is None:
            raise ValueError("The voice intent model did not return structured evidence")
        result = VoiceResult(transcript=transcript, details=response.output_parsed)
        write_json(voice_cassette(self.folder, audio, "openai"), json.loads(result.model_dump_json()))
        return result
