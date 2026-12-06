from .base import ExtractionProvider
from .replay_provider import ReplayProvider


def get_provider(settings, name=None) -> ExtractionProvider:
    name = name or settings.extraction_provider
    if name == "replay":
        return ReplayProvider(settings.data_dir / "cassettes", settings.replay_source)
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(settings)
    from .openai_provider import OpenAIProvider

    return OpenAIProvider(settings)
