# /// script
# requires-python = ">=3.11"
# dependencies = ["tomlkit"]
# ///
import argparse

import tomlkit


def _load(pyproject):
    with open(pyproject, encoding="utf-8") as f:
        return tomlkit.parse(f.read())


def clear_dependencies(pyproject):
    doc = _load(pyproject)
    doc["project"]["dependencies"] = []
    with open(pyproject, "w", encoding="utf-8") as f:
        f.write(tomlkit.dumps(doc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Strip [project] dependencies for the static build"
    )
    parser.add_argument(
        "--clear",
        metavar="PYPROJECT",
        required=True,
        help="empty [project] dependencies in the given pyproject.toml",
    )
    args = parser.parse_args()
    clear_dependencies(args.clear)
