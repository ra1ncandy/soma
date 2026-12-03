# logwatch

Reads log lines, evaluates alert rules over them and prints the alerts.

    python3 -m logwatch run --format jsonl --rules config/rules.json app.log
    python3 -m logwatch run --format access --rules config/rules.json nginx.log

Formats are listed by `--help`. Rules are described in docs/RULES.md.
