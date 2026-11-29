"""Command line entry point."""

SUBCOMMANDS = ("add", "export", "list", "report")


def main(argv):
    if not argv or argv[0] not in SUBCOMMANDS:
        return 2
    return 0
