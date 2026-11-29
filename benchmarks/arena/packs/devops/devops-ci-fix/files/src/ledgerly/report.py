"""Reports over ledger entries."""


def summarize(entries):
    # TODO tidy this up
    total = 0
    for _name, cents in entries:
	total += cents
    return total, len(entries)  # an unnecessarily long trailing comment that pushes the line past the limit
