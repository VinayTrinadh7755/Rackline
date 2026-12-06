from base64 import b64encode
from time import perf_counter

from anthropic import Anthropic, transform_schema

from rackline.extraction.schema import BOLExtraction

from .base import ExtractionProvider, ExtractionResult, bol_prompt, record


class AnthropicProvider(ExtractionProvider):
    name = "anthropic"

    def __init__(self, settings):
        if settings.anthropic_api_key is None:
            raise ValueError("ANTHROPIC_API_KEY is required for live Claude extraction")
        self.client = Anthropic(api_key=settings.anthropic_api_key.get_secret_value(), timeout=60)
        self.model = settings.anthropic_model
        self.folder = settings.data_dir / "cassettes"

    def extract(self, image_bytes, doc_sha256):
        start = perf_counter()
        response = self.client.messages.create(
            model=self.model, max_tokens=2400,
            tools=[{"name": "extract_bol", "description": "Record the visible BOL fields",
                    "input_schema": transform_schema(BOLExtraction), "strict": True}],
            tool_choice={"type": "tool", "name": "extract_bol"},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                              "data": b64encode(image_bytes).decode("ascii")}},
                {"type": "text", "text": bol_prompt()},
            ]}],
        )
        tool = next((block for block in response.content
                     if block.type == "tool_use" and block.name == "extract_bol"), None)
        if tool is None:
            raise ValueError("Claude did not return the BOL extraction tool result")
        result = ExtractionResult(BOLExtraction.model_validate(tool.input), response.model,
                                  round((perf_counter() - start) * 1000), response.model_dump(mode="json"))
        record(self.folder, doc_sha256, self.name, result)
        return result
