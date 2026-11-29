"""python3 -m invoice < input.txt

Prints the invoices to stdout (UTF-8) and exits 0. On any input error nothing is printed to
stdout, `error: <message>` goes to stderr, and the exit status is 2.
"""
import sys

from invoice.parser import parse
from invoice.render import render_all


def main():
    data = sys.stdin.buffer.read().decode("utf-8")
    try:
        text = render_all(parse(data))
    except ValueError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
