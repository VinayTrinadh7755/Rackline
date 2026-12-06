from json import loads

from rackline.extraction.fixtures import prepare_fixture_replay
from rackline.extraction.providers import get_provider
from rackline.services.accept import accept
from rackline.services.pipeline import ingest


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


