"""Corpus generator for docsqa-meeting-decisions (fictional team: Halyard platform team).

build() -> (files, answers, traps, info). CLI: gen.py write DIR | answers | info
"""
import datetime
import json
import os
import random
import sys

PEOPLE = [  # name, manager, joined, left
    ("Mira Osei", "", "2023-01-01", ""),
    ("Jonas Reuter", "", "2023-01-01", ""),
    ("Pavel Novak", "Mira Osei", "2023-02-01", ""),
    ("Ines Duarte", "Mira Osei", "2023-03-01", "2024-06-14"),
    ("Tomas Lindqvist", "Jonas Reuter", "2023-03-15", "2024-08-23"),
    ("Aiko Mori", "Jonas Reuter", "2023-06-01", ""),
    ("Gwen Hale", "Jonas Reuter", "2023-09-01", ""),
    ("Rafael Cruz", "Mira Osei", "2023-10-01", ""),
    ("Suki Bell", "Mira Osei", "2024-05-06", ""),
]
TOPICS = {"release-cadence": ["weekly", "biweekly", "monthly"], "schema-freeze": ["until Q2", "until Q3", "lifted"], "on-call": ["follow-the-sun", "single rota", "per-service rota"],
          "build-schedule": ["per commit", "nightly", "twice daily"], "log-retention": ["14 days", "30 days", "90 days"], "review-policy": ["one reviewer", "two reviewers", "owner plus one"]}
TASKS = ["Draft the migration plan", "Benchmark the new scheduler", "Write the runbook for failover", "Audit service accounts", "Prototype the rate limiter", "Clean up stale alerts",
         "Document the release checklist", "Evaluate the new log pipeline", "Plan the capacity review", "Fix flaky integration tests", "Update the onboarding guide", "Review vendor contract",
         "Design the backup verification", "Collect incident statistics", "Rotate signing keys", "Tune database vacuum settings"]


def d2(s):
    return datetime.date.fromisoformat(s)


def active_on(day):
    return [p for p in PEOPLE if d2(p[2]) <= day and (not p[3] or day < d2(p[3]))]


def simulate(seed):
    rng = random.Random(seed)
    day = datetime.date(2024, 1, 9)
    meetings = []
    ai = {}       # id -> dict
    nxt_ai = [1]
    nxt_d = [1]
    decisions = {}   # id -> dict(topic, value, date, status, supersedes, confirmed)
    inforce = {}     # topic -> decision id
    pending = {}     # topic -> decision id
    departed = set()
    mgr = {p[0]: p[1] for p in PEOPLE}
    transfers = []
    for mi in range(48):
        day += datetime.timedelta(days=rng.randint(5, 8))
        # departures take effect before the meeting
        for p in PEOPLE:
            if p[3] and d2(p[3]) <= day and p[0] not in departed:
                departed.add(p[0])
                for a in ai.values():
                    if a["owner"] == p[0] and a["status"] == "open":
                        a["owner"] = mgr[p[0]]
                        a["moved"] = True
                        transfers.append((a["id"], p[0], mgr[p[0]], p[3]))
        act = active_on(day)
        names = [p[0] for p in act]
        attend = sorted(rng.sample(names, min(len(names), rng.randint(5, 8))))
        m = dict(date=day, attendees=attend, apologies=[n for n in names if n not in attend][:2], decisions=[], actions=[], corrections=[], kind=rng.choice(["weekly-sync", "planning", "design-review", "weekly-sync"]))
        # decisions
        for _ in range(rng.choice([0, 1, 1, 2])):
            topic = rng.choice(sorted(TOPICS))
            if topic in pending:
                if rng.random() < 0.6:
                    did = pending.pop(topic)
                    dd = decisions[did]
                    dd["confirmed"] = day
                    dd["status"] = "inforce"
                    if topic in inforce:
                        decisions[inforce[topic]]["status"] = "superseded"
                    inforce[topic] = did
                    m["decisions"].append("Confirmed %s." % did)
                continue
            value = rng.choice([v for v in TOPICS[topic] if topic not in inforce or decisions[inforce[topic]]["value"] != v])
            did = "D-%03d" % nxt_d[0]
            nxt_d[0] += 1
            tentative = rng.random() < 0.35
            sup = inforce.get(topic)
            decisions[did] = dict(id=did, topic=topic, value=value, date=day, tentative=tentative, supersedes=sup, confirmed=None, status="inforce")
            if tentative:
                pending[topic] = did
                decisions[did]["status"] = "tentative"
                m["decisions"].append("%s [tentative] (topic: %s): proposal, %s.%s" % (did, topic, value, (" Would supersede %s." % sup) if sup else ""))
            else:
                if sup:
                    decisions[sup]["status"] = "superseded"
                inforce[topic] = did
                m["decisions"].append("%s [firm] (topic: %s): %s.%s" % (did, topic, value, (" Supersedes %s." % sup) if sup else ""))
        # actions: events on existing items
        open_ids = sorted(i for i, a in ai.items() if a["status"] == "open")
        done_ids = sorted(i for i, a in ai.items() if a["status"] == "done" and a["owner"] not in departed)
        for _ in range(rng.randint(1, 3)):
            r = rng.random()
            if r < 0.30 or not open_ids:
                aid = "AI-%03d" % nxt_ai[0]
                nxt_ai[0] += 1
                owner = rng.choice(names)
                due = day + datetime.timedelta(days=rng.randint(10, 75))
                ai[aid] = dict(id=aid, owner=owner, due=due, status="open", created=day, moved=False, done_dates=[], printed_due=due, corrected=False, reassigned=False, due_moved=False)
                m["actions"].append("%s (owner: %s, due %s): %s." % (aid, owner, due.isoformat(), rng.choice(TASKS)))
                open_ids.append(aid)
            elif r < 0.45:
                aid = rng.choice(open_ids)
                new = rng.choice([n for n in names if n != ai[aid]["owner"]])
                ai[aid]["owner"] = new
                ai[aid]["reassigned"] = True
                m["actions"].append("%s: owner changed to %s." % (aid, new))
            elif r < 0.62:
                aid = rng.choice(open_ids)
                new = day + datetime.timedelta(days=rng.randint(7, 60))
                ai[aid]["due"] = new
                ai[aid]["due_moved"] = True
                m["actions"].append("%s: due moved to %s." % (aid, new.isoformat()))
            elif r < 0.80:
                aid = rng.choice(open_ids)
                ai[aid]["status"] = "done"
                ai[aid]["done_dates"].append(day)
                m["actions"].append("%s: done." % aid)
                open_ids.remove(aid)
            elif r < 0.86:
                aid = rng.choice(open_ids)
                ai[aid]["status"] = "dropped"
                m["actions"].append("%s: dropped." % aid)
                open_ids.remove(aid)
            elif r < 0.92 and done_ids:
                aid = rng.choice(done_ids)
                ai[aid]["status"] = "open"
                m["actions"].append("%s: reopened." % aid)
                done_ids.remove(aid)
                open_ids.append(aid)
            else:
                cand = [i for i in open_ids if not ai[i]["due_moved"] and not ai[i]["corrected"] and ai[i]["created"] < day]
                if cand:
                    aid = rng.choice(cand)
                    new = ai[aid]["due"] + datetime.timedelta(days=rng.choice([-9, -5, 5, 9, 14]))
                    m["corrections"].append("Correction to the %s minutes: %s is due %s, not %s." % (ai[aid]["created"].isoformat(), aid, new.isoformat(), ai[aid]["due"].isoformat()))
                    ai[aid]["due"] = new
                    ai[aid]["corrected"] = True
        meetings.append(m)
    return rng, meetings, ai, decisions, inforce, transfers


def build():
    seed = 1
    while True:
        rng, meetings, ai, decisions, inforce, transfers = simulate(seed)
        end = datetime.date(2024, 12, 1)
        reassigned_after_transfer = [t for t in transfers if ai[t[0]]["owner"] != t[2]]
        owner_pick = [t for t in transfers if ai[t[0]]["status"] == "open"]
        due_pick = [a for a in ai.values() if a["corrected"] and a["due_moved"] is False and a["status"] == "open"]
        due_pick2 = [a for a in ai.values() if a["due_moved"] and a["status"] == "open"]
        redone = [a for a in ai.values() if len(a["done_dates"]) >= 2 and a["status"] == "done"]
        tent_void = [d for d in decisions.values() if d["status"] == "tentative"]
        topic_pick = [t for t, did in inforce.items() if decisions[did]["supersedes"] and any(x["tentative"] and x["topic"] == t and x["status"] == "tentative" for x in decisions.values())]
        sup_count = sum(1 for d in decisions.values() if d["status"] == "superseded")
        overdue = sorted(a["id"] for a in ai.values() if a["status"] == "open" and a["due"] < end)
        mgr_open = {}
        for a in ai.values():
            if a["status"] == "open":
                mgr_open[a["owner"]] = mgr_open.get(a["owner"], 0) + 1
        if owner_pick and due_pick and due_pick2 and redone and topic_pick and len(overdue) >= 4 and sup_count >= 4:
            break
        seed += 1
    # picks
    t_pick = owner_pick[0]
    pick_owner_ai = t_pick[0]
    pick_due_ai = due_pick[0]["id"]
    pick_redone = redone[0]["id"]
    topic = topic_pick[0]
    mgr_name = t_pick[2]
    counts = {}
    for a in ai.values():
        if a["status"] == "open":
            counts[a["owner"]] = counts.get(a["owner"], 0) + 1
    person_open = mgr_name
    att_person = "Gwen Hale"
    attendance = sum(1 for m in meetings if att_person in m["attendees"])
    answers = {
        "q1": ai[pick_owner_ai]["owner"],
        "q2": ai[pick_due_ai]["due"].isoformat(),
        "q3": counts.get(person_open, 0),
        "q4": inforce[topic],
        "q5": overdue,
        "q6": sup_count,
        "q7": ai[pick_redone]["done_dates"][-1].isoformat(),
        "q8": attendance,
    }
    # tempting wrong answers
    pending_dec = next(x for x in decisions.values() if x["tentative"] and x["topic"] == topic and x["status"] == "tentative")
    traps = {
        "q1": t_pick[1],   # the departed person: where the item was before the transfer
        "q2": ai[pick_due_ai]["printed_due"].isoformat(),
        "q3": counts.get(person_open, 0) - sum(1 for t in transfers if t[2] == person_open and ai[t[0]]["status"] == "open" and ai[t[0]]["owner"] == person_open),
        "q4": pending_dec["id"],
        "q5": [x for x in overdue if x != overdue[0]],
        "q6": sup_count + len([d for d in decisions.values() if d["status"] == "tentative"]),
        "q7": ai[pick_redone]["done_dates"][0].isoformat(),
        "q8": attendance + sum(1 for m in meetings if att_person in m["apologies"]),
    }
    for k in list(traps):
        if traps[k] == answers[k]:
            traps[k] = traps[k] + 1 if isinstance(traps[k], int) else traps[k]
    # ---------- render ----------
    files = {}
    for m in meetings:
        text = "# %s, %s\n\nDate: %s\nAttendees: %s\nApologies: %s\n\n" % (m["kind"].replace("-", " ").title(), m["date"].isoformat(), m["date"].isoformat(), ", ".join(m["attendees"]), ", ".join(m["apologies"]) or "none")
        text += "## Discussion\n\n%s\n\n" % " ".join(rng.choice(["We reviewed the dashboards.", "Capacity looks fine for now.", "The vendor call is still pending.", "Nobody objected.", "Metrics were flat week over week.", "The incident review was moved."]) for _ in range(4))
        text += "## Decisions\n\n" + ("".join("- %s\n" % x for x in m["decisions"]) or "- none\n")
        text += "\n## Actions\n\n" + ("".join("- %s\n" % x for x in m["actions"]) or "- none\n")
        if m["corrections"]:
            text += "\n## Corrections\n\n" + "".join("- %s\n" % x for x in m["corrections"])
        files["meetings/%s-%s.md" % (m["date"].isoformat(), m["kind"])] = text
    for i in range(4):
        m = rng.choice(meetings)
        files["meetings/%s-%s-DRAFT.md" % (m["date"].isoformat(), m["kind"])] = "# DRAFT, not the minutes\n\nDate: %s\n\n## Actions\n\n- AI-%03d (owner: %s, due %s): %s.\n" % (
            m["date"].isoformat(), rng.randint(1, 30), rng.choice(PEOPLE)[0], (m["date"] + datetime.timedelta(days=rng.randint(5, 80))).isoformat(), rng.choice(TASKS))
    files["people.csv"] = "name,manager,joined,left\n" + "".join("%s,%s,%s,%s\n" % p for p in PEOPLE)
    files["decisions/INDEX.md"] = "# Decision index (maintained by hand, last updated in spring)\n\n" + "".join(
        "- %s (%s): %s\n" % (d["id"], d["topic"], d["value"]) for d in sorted(decisions.values(), key=lambda x: x["id"])[:12])
    for t in sorted(TOPICS)[:4]:
        files["projects/%s.md" % t] = "# Project: %s\n\nCurrent policy: %s (as of the kickoff).\nOwner: %s.\n" % (t, TOPICS[t][0], rng.choice(PEOPLE)[0])
    files["README.md"] = ("# Halyard platform team notes (fictional)\n\nmeetings/ holds the minutes, one file per meeting; files ending in -DRAFT.md are not minutes. "
                          "people.csv lists the team. decisions/ and projects/ are summaries maintained by hand and may be stale.\n")
    info = {"q1": pick_owner_ai, "q2": pick_due_ai, "q3": person_open, "q4": topic, "q7": pick_redone, "q8": att_person, "asof": end.isoformat()}
    return files, answers, traps, info


def main(argv):
    files, answers, traps, info = build()
    if argv[1] == "write":
        for path, text in files.items():
            p = os.path.join(argv[2], path)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(text)
        return 0
    if argv[1] == "answers":
        print(json.dumps(answers, indent=1))
        return 0
    if argv[1] == "info":
        print(json.dumps(info))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
