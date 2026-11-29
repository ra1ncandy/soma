"""python3 -m opskit.cli task NAME ARG | batch SIZE ITEM... | summary NAME:STATUS:SECONDS..."""
import sys

from opskit import batch, report, tasks


def main(argv, out=None):
    out = out or sys.stdout
    cmd, rest = argv[0], argv[1:]
    if cmd == "task":
        print(tasks.run_task(rest[0], rest[1]), file=out)
    elif cmd == "batch":
        for b in batch.plan_batches([rest[1:]], int(rest[0])):
            print(" ".join(b), file=out)
    elif cmd == "summary":
        runs = []
        for spec in rest:
            name, status, seconds = spec.split(":")
            runs.append({"name": name, "status": status, "seconds": int(seconds)})
        for line in report.summarize_runs(runs):
            print(line, file=out)
    else:
        print("unknown command: %s" % cmd, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
