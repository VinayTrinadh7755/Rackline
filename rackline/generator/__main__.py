from argparse import ArgumentParser

from rackline.config import get_settings
from rackline.generator.build import build

parser = ArgumentParser(description="Generate synthetic Rackline demo documents")
commands = parser.add_subparsers(dest="command", required=True)
build_command = commands.add_parser("build")
build_command.add_argument("--seed", type=int, default=42)

if __name__ == "__main__":
    args = parser.parse_args()
    truth = build(get_settings().data_dir, args.seed)
    print(f"Built {len(truth['bols'])} BOLs and {len(truth['invoices'])} invoice CSVs.")
