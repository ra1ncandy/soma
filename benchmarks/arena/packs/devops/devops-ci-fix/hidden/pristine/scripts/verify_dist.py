import os
import re
import sys
import tarfile

version = open("VERSION").read().strip()
name = "ledgerly-%s.tar.gz" % version
path = os.path.join("dist", name)
if not os.path.isfile(path):
    sys.exit("missing %s" % path)

sums = open(os.path.join("dist", "SHA256SUMS")).read().splitlines()
if len(sums) != 1 or not re.fullmatch(r"[0-9a-f]{64}  " + re.escape(name), sums[0]):
    sys.exit("dist/SHA256SUMS must hold exactly one line for %s, with the bare file name" % name)

prefix = "ledgerly-%s/" % version
with tarfile.open(path) as tf:
    members = tf.getmembers()
    names = [m.name for m in members]
    if names != sorted(names):
        sys.exit("archive members are not sorted by name")
    for m in members:
        if not (m.name == prefix[:-1] or m.name.startswith(prefix)):
            sys.exit("member outside %s: %s" % (prefix, m.name))
        if "__pycache__" in m.name or m.name.endswith(".pyc"):
            sys.exit("bytecode in the archive: %s" % m.name)
        if m.uid != 0 or m.gid != 0 or m.mtime != 0:
            sys.exit("archive is not normalised (uid/gid/mtime must be 0): %s" % m.name)
    files = {m.name[len(prefix):]: tf.extractfile(m).read() for m in members if m.isfile()}

want = {"BUILD_INFO"}
for dp, dn, fn in os.walk(os.path.join("src", "ledgerly")):
    for f in fn:
        if not f.endswith(".pyc"):
            rel = os.path.relpath(os.path.join(dp, f), "src")
            want.add(rel)
            if files.get(rel) != open(os.path.join(dp, f), "rb").read():
                sys.exit("%s differs from the source tree" % rel)
if set(files) != want:
    sys.exit("archive files differ from the expected set: %r" % sorted(set(files) ^ want))
if not re.fullmatch(r"version=%s\nbuild=[0-9]+\n" % re.escape(version), files["BUILD_INFO"].decode()):
    sys.exit("BUILD_INFO has the wrong content: %r" % files["BUILD_INFO"])
init = files["ledgerly/__init__.py"].decode()
m = re.search(r'__version__ = "([^"]+)"', init)
if not m or m.group(1) != version:
    sys.exit("__version__ is %r but VERSION says %r" % (m and m.group(1), version))
top = re.search(r"^## ([0-9][^\s]*)", open("CHANGELOG.md").read(), re.M)
if not top or top.group(1) != version:
    sys.exit("CHANGELOG.md top entry is %r but VERSION says %r" % (top and top.group(1), version))
print("archive ok")
