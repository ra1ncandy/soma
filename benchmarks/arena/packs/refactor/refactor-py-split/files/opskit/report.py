"""Text reports about job runs."""
from opskit.helpers import group_by, human_duration, pluralize, truncate


def summarize_runs(runs):
    """runs: list of dicts with name, status, seconds. One line per status, then a total."""
    lines = []
    by_status = group_by(runs, lambda r: r["status"])
    for status in sorted(by_status):
        group = by_status[status]
        total = sum(r["seconds"] for r in group)
        lines.append("%s: %s in %s" % (status, pluralize(len(group), "run"), human_duration(total)))
    lines.append("total: %s" % pluralize(len(runs), "run"))
    return lines


def run_label(run, width=24):
    return truncate("%s (%s)" % (run["name"], run["status"]), width)
