from base64 import b64encode
from time import perf_counter

from openai import OpenAI

from rackline.extraction.schema import BOLExtraction

from .base import ExtractionProvider, ExtractionResult, bol_prompt, record


class OpenAIProvider(ExtractionProvider):
    name = "openai"

    def __init__(self, settings):
        if settings.openai_api_key is None:
            raise ValueError("OPENAI_API_KEY is required for live GPT extraction")
        self.client = OpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=60)
        self.model = settings.openai_model
        self.folder = settings.data_dir / "cassettes"

    def extract(self, image_bytes, doc_sha256):
        start = perf_counter()
        response = self.client.responses.parse(
            model=self.model, max_output_tokens=2400, text_format=BOLExtraction,
            input=[{"role": "user", "content": [
                {"type": "input_text", "text": bol_prompt()},
                {"type": "input_image", "detail": "high",
                 "image_url": "data:image/png;base64," + b64encode(image_bytes).decode("ascii")},
            ]}],
        )
        if response.output_parsed is None:
            raise ValueError("GPT did not return a valid BOL extraction")
        result = ExtractionResult(response.output_parsed, response.model,
                                  round((perf_counter() - start) * 1000), response.model_dump(mode="json"))
        record(self.folder, doc_sha256, self.name, result)
        return result
