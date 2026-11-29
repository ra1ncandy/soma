"""Reports over ledger entries."""


def summarize(entries):
    # TODO(#12) tidy this up
    total = 0
    for _name, cents in entries:
        total += cents
    return total, len(entries)
