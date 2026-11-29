import json
import sys

from .aggregate import aggregate
from .dedupe import dedupe
from .enrich import enrich
from .normalize import normalize
from .parse import parse


def run(csv_path, rates_path):
    with open(csv_path, encoding="utf-8") as f:
        records = parse(f)
    with open(rates_path) as f:
        rates = json.load(f)
    return aggregate(enrich(dedupe(normalize(records)), rates))


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], sys.argv[2]), indent=1))
