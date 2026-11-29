"""Reference triage (held out)."""
import csv
import email
import email.policy
import io
import json
import os
import re
from email.utils import parseaddr

LEVELS = ["P1", "P2", "P3", "P4"]


def norm_id(v):
    if v is None:
        return None
    v = str(v).strip()
    m = re.search(r"<([^<>]*)>", v)
    if m:
        v = m.group(1)
    return v.strip().lower() or None


def load(mail_dir):
    msgs = []
    for name in sorted(os.listdir(mail_dir)):
        if not name.endswith(".eml"):
            continue
        with open(os.path.join(mail_dir, name), "rb") as f:
            m = email.message_from_binary_file(f, policy=email.policy.default)
        body_part = m.get_body(preferencelist=("plain",))
        body = body_part.get_content() if body_part is not None else ""
        msgs.append({
            "id": norm_id(m["Message-ID"]),
            "parent": norm_id(m["In-Reply-To"]),
            "from": parseaddr(str(m["From"]))[1].strip().lower(),
            "subject": " ".join(str(m["Subject"] or "").split()),
            "body": body,
        })
    return msgs


def triage(mail_dir, routing, vip_text):
    vips = set()
    for line in vip_text.splitlines():
        line = line.strip().lower()
        if line and not line.startswith("#"):
            vips.add(line)
    msgs = load(mail_dir)
    by_id = {m["id"]: m for m in msgs}

    def root_of(m):
        seen = set()
        while m["parent"] in by_id and m["id"] not in seen:
            seen.add(m["id"])
            m = by_id[m["parent"]]
        return m

    threads = {}
    for m in msgs:
        threads.setdefault(root_of(m)["id"], []).append(m)
    esc = re.compile(r"\b(" + "|".join(re.escape(w) for w in routing["escalate_words"]) + r")\b", re.I)
    rows = []
    for rid in sorted(threads):
        root = by_id[rid]
        text = (root["subject"] + "\n" + root["body"]).lower()
        cat = routing["default"]
        for c in routing["categories"]:
            if any(k in text for k in c["keywords"]):
                cat = c
                break
        pri = cat["priority"]
        if cat["name"] != "spam":
            bump = any(m["from"] in vips or esc.search(m["subject"] + "\n" + m["body"]) for m in threads[rid])
            if bump:
                pri = LEVELS[max(0, LEVELS.index(pri) - 1)]
        rows.append([rid, root["subject"], cat["name"], pri, cat["assignee"], str(len(threads[rid]))])
    return rows


def render(rows):
    b = io.StringIO(newline="")
    w = csv.writer(b, lineterminator="\n")
    w.writerow(["thread_id", "subject", "category", "priority", "assignee", "messages"])
    for r in rows:
        w.writerow(r)
    return b.getvalue()
