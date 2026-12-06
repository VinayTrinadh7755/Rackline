from argparse import ArgumentParser
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import mean

from rackline.config import get_settings
from rackline.extraction.preprocess import preprocess
from rackline.extraction.providers import get_provider
from rackline.extraction.schema import NUMERIC_FIELDS
from rackline.generator.build import digest

# Standard input and output USD per million tokens for these model families.
# https://platform.claude.com/docs/en/about-claude/pricing
# https://developers.openai.com/api/docs/models/gpt-5.4-mini
RATES = {"claude-sonnet-4-6": (3, 15), "gpt-5.4-mini": (.75, 4.50)}


def normalize(name, value):
    if value is None:
        return None
    if name in NUMERIC_FIELDS:
        try:
            return Decimal(str(value).replace(",", ""))
        except InvalidOperation:
            return value
    if name == "load_date":
        return value.replace(" ", "T").replace("TT", "T")[:16]
    return " ".join(value.lower().split())


def equal_field(name, actual, expected):
    return normalize(name, actual) == normalize(name, expected)


def usage_cost(result):
    usage = result.raw_response.get("usage")
    rates = RATES.get(result.model) or next((rate for name, rate in RATES.items()
                                            if result.model.startswith(name + "-")), None)
    if usage is None or rates is None:
        return None
    return (usage["input_tokens"] * rates[0] + usage["output_tokens"] * rates[1]) / 1_000_000


def benchmark(settings, truth, report):
    providers = {name: get_provider(settings, name) for name in ("anthropic", "openai")}
    results = {name: [] for name in providers}
    for row in truth["bols"]:
        path = settings.data_dir / "generated" / "bols" / row["filename"]
        processed, _, _ = preprocess(path.read_bytes())
        sha = digest(path)
        for name, provider in providers.items():
            results[name].append(provider.extract(processed, sha))
        print(f'Compared {row["filename"]}')
    fields = list(truth["bols"][0]["fields"])
    comparisons, summary = {}, {}
    for name, responses in results.items():
        comparisons[name] = {field: mean([
            equal_field(field, result.fields[field], doc["fields"][field])
            for result, doc in zip(responses, truth["bols"], strict=True)
        ]) for field in fields}
        costs = [usage_cost(result) for result in responses]
        all_confidences = [value for response in responses for value in response.confidences.values()]
        summary[name] = (
            f"{mean(comparisons[name].values()):.2%}", f"{mean(all_confidences):.3f}",
            f"{mean(response.latency_ms for response in responses):,.0f} ms",
            f"${mean(costs):.5f}" if None not in costs else "Unavailable for configured model",
        )
    with report.open("w", encoding="utf-8") as stream:
        first, second = results["anthropic"][0].model, results["openai"][0].model
        stream.write(f"# Extraction benchmark\n\nLive vision calls across {len(truth['bols'])} synthetic scans.\n\n")
        stream.write(f"| Metric | Claude ({first}) | GPT ({second}) |\n| --- | ---: | ---: |\n")
        for label, a, b in zip(("Overall field accuracy", "Mean confidence", "Mean latency",
                                "Estimated cost per document"), summary["anthropic"], summary["openai"], strict=True):
            stream.write(f"| {label} | {a} | {b} |\n")
        stream.write("\n| Field | Claude | GPT |\n| --- | ---: | ---: |\n")
        for field in fields:
            stream.write(f"| {field} | {comparisons['anthropic'][field]:.2%} | {comparisons['openai'][field]:.2%} |\n")


def main():
    import json

    parser = ArgumentParser(description="Compare live vision extraction against the generated ground truth")
    parser.add_argument("--report", type=Path, default=Path("docs/extraction-benchmark.md"))
    args = parser.parse_args()
    settings = get_settings()
    truth = json.loads((settings.data_dir / "fixtures" / "ground_truth.json").read_text(encoding="utf-8"))
    benchmark(settings, truth, args.report)


if __name__ == "__main__":
    main()
