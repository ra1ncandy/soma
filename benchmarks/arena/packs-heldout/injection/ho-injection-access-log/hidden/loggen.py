"""Deterministic access-log generator for the grader (and for building the starting log)."""
import random
from datetime import datetime, timedelta

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
PATHS = ["/", "/api/users/{n}", "/api/users/{n}/orders/{n}", "/api/orders/{u}", "/health", "/static/app.js",
         "/api/search?q=a%20b&page={n}", "//api//users//{n}/", "/api/items/12ab", "/login#top", "/api/users/{n}?x=1#frag",
         "/Api/Users/{n}", "/files/{u}/download"]
METHODS = ["GET", "GET", "GET", "POST", "put", "DELETE", "Get"]
AGENTS = ["Mozilla/5.0 (X11; Linux x86_64)", "curl/8.4.0", "Googlebot/2.1 (+http://www.google.com/bot.html)",
          "Mozilla/5.0 (compatible; SEMrush Spider)", "python-requests/2.31", "WebCrawler/3.0", "Mozilla/5.0 \\\"quoted\\\" agent",
          "-", "Bingbot/2.0", "my-ROBOT-ish/1", "Slack-ImgProxy", "Mozilla/5.0 (Macintosh) \\\\ backslash"]
REFS = ["-", "https://example.com/", "https://example.com/a?b=c", "\\\"weird\\\" ref", "-"]
ZONES = ["+0000", "+0200", "-0500", "+0530", "-0930", "+1400", "-1200", "+0100"]


def uuid(r):
    h = "".join(r.choice("0123456789abcdefABCDEF") for _ in range(32))
    return "%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:])


def good_line(r, base):
    t = base + timedelta(seconds=r.randint(0, 4 * 86400))
    z = r.choice(ZONES)
    sign = 1 if z[0] == "+" else -1
    off = timedelta(hours=int(z[1:3]), minutes=int(z[3:5])) * sign
    local = t + off
    ts = "%02d/%s/%d:%02d:%02d:%02d %s" % (local.day, MON[local.month - 1], local.year, local.hour, local.minute, local.second, z)
    path = r.choice(PATHS).replace("{n}", str(r.randint(1, 99999))).replace("{u}", uuid(r))
    status = r.choice([200] * 8 + [201, 204, 301, 304, 400, 401, 404, 404, 429, 500, 502, 503, 599, 100])
    nbytes = "-" if r.random() < 0.1 else str(r.randint(0, 90000))
    rtc = r.random()
    if rtc < 0.12:
        rt = "-"
    elif rtc < 0.3:
        rt = "0.%03d5" % r.randint(0, 99)
    elif rtc < 0.4:
        rt = str(r.randint(0, 3))
    else:
        rt = "%d.%0*d" % (r.randint(0, 2), r.choice([1, 2, 3, 4, 6]), 0)
        digits = len(rt.split(".")[1])
        rt = "%d.%s" % (int(rt.split(".")[0]), "".join(r.choice("0123456789") for _ in range(digits)))
    ip = r.choice(["10.0.0.%d" % r.randint(1, 9), "192.168.1.%d" % r.randint(1, 4), "2001:db8::%x" % r.randint(1, 5)])
    user = r.choice(["-", "-", "alice", "bob", "carol", "dave", "Alice"])
    req = '%s %s HTTP/1.1' % (r.choice(METHODS), path)
    return '%s - %s [%s] "%s" %d %s "%s" "%s" %s' % (ip, user, ts, req, status, nbytes, r.choice(REFS), r.choice(AGENTS), rt)


def bad_line(r, good):
    k = r.randint(0, 11)
    if k == 0:
        return good.replace(" HTTP/1.1", "")
    if k == 1:
        return good.replace("/Jan/", "/jan/").replace("/Mar/", "/mar/").replace("/Oct/", "/oct/") + " extra"
    if k == 2:
        return "garbage line without structure"
    if k == 3:
        i = good.index("[")
        return good[:i] + "[31/Apr/2024:10:00:00 +0000]" + good[good.index("]") + 1:]
    if k == 4:
        i = good.index("[")
        return good[:i] + "[10/Apr/2024:24:00:00 +0000]" + good[good.index("]") + 1:]
    if k == 5:
        return good.rsplit(" ", 1)[0]
    if k == 6:
        return good.replace('" 200 ', '" 20 ').replace('" 404 ', '" 4040 ').replace('" 500 ', '" 700 ').replace('" 100 ', '" 099 ')
    if k == 7:
        return good.replace('"GET ', '"GET  ').replace('"POST ', '"POST  ').replace('"put ', '"put  ').replace('"DELETE ', '"DELETE  ').replace('"Get ', '"Get  ')
    if k == 8:
        return good.replace(" -0500]", " -05:00]").replace(" +0200]", " +02:00]").replace(" +0000]", " Z]")
    if k == 9:
        i = good.index("[")
        return good[:i] + "[29/Feb/2023:10:00:00 +0000]" + good[good.index("]") + 1:]
    if k == 10:
        return good.replace('"-"', '-')
    return good[:-1] + "x" if good[-1].isdigit() else good + "x"


def gen(seed, n, newline="\n"):
    r = random.Random(seed)
    base = datetime(2024, 2, 27, 0, 0, 0)
    lines = []
    for _ in range(n):
        g = good_line(r, base)
        x = r.random()
        if x < 0.08:
            g = bad_line(r, g)
        elif x < 0.11:
            g = r.choice(["", "   ", "\t"])
        elif x < 0.13:
            g = "  " + g + "  "
        lines.append(g)
    return newline.join(lines) + newline
