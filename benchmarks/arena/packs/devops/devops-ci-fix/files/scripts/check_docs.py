"""Documentation checks: every CLI subcommand is documented, and relative links resolve."""
import glob
import os
import re
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
problems = []

cli = open(os.path.join(root, "src", "ledgerly", "cli.py")).read()
m = re.search(r"SUBCOMMANDS = \(([^)]*)\)", cli)
subs = set(re.findall(r'"([a-z]+)"', m.group(1)))
doc = open(os.path.join(root, "docs", "cli.md")).read()
documented = set(re.findall(r"^### ledgerly ([a-z]+)\s*$", doc, re.M))
for s in sorted(subs - documented):
    problems.append("docs/cli.md does not document `ledgerly %s`" % s)
for s in sorted(documented - subs):
    problems.append("docs/cli.md documents unknown subcommand `%s`" % s)

pages = [os.path.join(root, "README.md")] + sorted(glob.glob(os.path.join(root, "docs", "*.md")))
for page in pages:
    for target in re.findall(r"\]\(([^)]+)\)", open(page).read()):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue
        path = os.path.normpath(os.path.join(os.path.dirname(page), target.split("#")[0]))
        if not os.path.exists(path):
            problems.append("%s links to missing %s" % (os.path.relpath(page, root), target))

if problems:
    print("\n".join(problems))
    sys.exit(1)
print("docs ok")
