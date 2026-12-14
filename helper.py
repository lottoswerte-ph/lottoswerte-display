"""LottoSwerte helper: reads today's PCSO results, saves them, and serves the display page.
Needs only Python 3 (no extra installs). Run with start.bat, or: py helper.py test
"""
import json, os, re, sys, threading, time, urllib.request
from datetime import datetime, timezone, timedelta
from html import unescape
from urllib.parse import quote
import zipfile, struct
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

os.chdir(os.path.dirname(os.path.abspath(__file__)))
PH = timezone(timedelta(hours=8))   # Philippine time, whatever the PC clock says
PORT, REFRESH = 8765, 120           # check for new results every 2 minutes
MONTHS = ["january","february","march","april","may","june","july","august",
          "september","october","november","december"]

# Weekday: 0=Mon ... 6=Sun  (from your weekly draw schedule)
SCHEDULE = {
    "Ultra Lotto 6/58": [6, 1, 4], "Grand Lotto 6/55": [0, 2, 5],
    "Super Lotto 6/49": [6, 1, 3], "Mega Lotto 6/45": [0, 2, 4],
    "Lotto 6/42": [1, 3, 5], "6D Lotto": [1, 3, 5], "4D Lotto": [0, 2, 4],
}
DIGITS = ["Swertres 2PM", "Swertres 5PM", "Swertres 9PM", "2D 2PM", "2D 5PM", "2D 9PM"]
COUNT = {"6/": 6, "6D": 6, "4D": 4, "Sw": 3, "2D": 2}   # how many numbers each game has


def need(game):
    return COUNT["6/" if "6/" in game else game[:2]]


def source_url(now):
    # Source: GMA Network's daily lotto page (copies PCSO). Same text layout every day.
    return "https://www.gmanetwork.com/news/lotto/results-%s-%02d-%d/" % (MONTHS[now.month - 1], now.day, now.year)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")


def parse(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = unescape(re.sub(r"<[^>]+>", "\n", html))
    out = {}
    for g in list(SCHEDULE) + DIGITS:
        m = re.search(re.escape(g) + r"\s*:\s*([\d\s]+?)\s*P\s*([\d,]+(?:\.\d+)?)", text)
        if m and len(m.group(1).split()) == need(g):
            out[g] = {"numbers": m.group(1).split(), "prize": m.group(2)}
            continue
        k = need(g)   # same line without a prize (GMA does this for 2D)
        m = re.search(re.escape(g) + r"\s*:\s*((?:\d+\s+){%d}\d+)(?!\d)" % (k - 1), text)
        if m:
            out[g] = {"numbers": m.group(1).split(), "prize": ""}
    return out


LP_PAGES = [("https://www.lottopcso.com/swertres-result-today/", "Swertres", "4,500", 3),
            ("https://www.lottopcso.com/ez2-result-today/", "2D", "4,000", 2)]


def parse_lp(html, now, prefix, prize, count):
    """Read today's 2 PM / 5 PM / 9 PM numbers from a lottopcso.com page (it posts each draw within minutes)."""
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = unescape(re.sub(r"<[^>]+>", "\n", html))
    label = "%s %d, %d" % (MONTHS[now.month - 1].capitalize(), now.day, now.year)
    m = re.search(re.escape(label) + r"\s*(?:2D|3D)\s*Lotto\s*Results", text, re.I)
    if not m:
        return {}   # today's post is not up yet
    out = {}
    for hr, ap, nums in re.findall(r"\b(\d{1,2}):00\s*([AP]M)\W*?(\d+(?:\s*-\s*\d+)+)", text[m.end():m.end() + 600], re.I):
        n = [x.strip() for x in nums.split("-")]
        if len(n) == count:
            out["%s %d%s" % (prefix, int(hr), ap.upper())] = {"numbers": n, "prize": prize}
    return out


def pn_url(now, kind):
    return "https://philnews.ph/%d/%02d/%02d/%s-result-today-%s-%s-%d-%d/" % (
        now.year, now.month, now.day, kind, DAYNAMES[now.weekday()], MONTHS[now.month - 1], now.day, now.year)


def parse_pn(html, prefix, prize, count):
    """philnews.ph: today's table comes first, 'Result Yesterday' table after it."""
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = unescape(re.sub(r"<[^>]+>", "\n", html))
    cut = text.find("Result Yesterday")
    seg = text[:cut] if cut > 0 else text
    out = {}
    for hr, ap, nums in re.findall(r"\b(\d{1,2}):00\s*([AP]M)\W*?(\d+(?:\s*-\s*\d+)+)", seg, re.I):
        n = [x.strip() for x in nums.split("-")]
        if len(n) == count:
            out["%s %d%s" % (prefix, int(hr), ap.upper())] = {"numbers": n, "prize": prize}
    return out


MANUAL_HEAD = ("# Type each result here right after it is drawn, one per line, like these two:\n"
               "# 2D 2PM = 22 13\n# 3D 5PM = 0 1 6\n"
               "# (use 2PM, 5PM or 9PM.  Remove the # in front of a line you type.  This file clears itself every new day.)\n")


def apply_manual(results, today, state):
    """Results typed by hand in manual-results.txt always win (backup when no website can be reached)."""
    path = "manual-results.txt"
    if state.get("manual_day") != today or not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(MANUAL_HEAD)
        state["manual_day"] = today
    got = {}
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\s*(2D|EZ2|3D|SWERTRES)\s*(\d{1,2})\s*(?:PM)?\s*[=:]\s*(.+)", line, re.I)
        if not m:
            continue
        game, hr, rest = m.groups()
        two = game.upper() in ("2D", "EZ2")
        digits, toks = re.findall(r"\d", rest), re.findall(r"\d+", rest)
        if two:
            nums = [t.zfill(2) for t in toks] if len(toks) == 2 else ([("".join(digits[:2])), "".join(digits[2:])] if len(digits) == 4 else [])
        else:
            nums = digits if len(digits) == 3 else []
        if hr in ("2", "5", "9") and nums:
            got["%s %sPM" % ("2D" if two else "Swertres", hr)] = {"numbers": nums, "prize": "4,000" if two else "4,500"}
    results.update(got)
    if got:
        print("   typed by hand:", ", ".join(got))


HOME_URL = "https://www.lottopcso.com/"
LOTTO_LABEL = {"6/58 Ultra Lotto": "Ultra Lotto 6/58", "6/55 Grand Lotto": "Grand Lotto 6/55", "6/49 Super Lotto": "Super Lotto 6/49",
               "6/45 Mega Lotto": "Mega Lotto 6/45", "6/42 Lotto": "Lotto 6/42"}
MIN_JACKPOT = {"Ultra Lotto 6/58": 75e6, "Grand Lotto 6/55": 45e6, "Super Lotto 6/49": 25e6, "Mega Lotto 6/45": 15e6, "Lotto 6/42": 10e6}
DATE_RE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


def iso(label):
    m = re.match(r"([A-Za-z]+) (\d{1,2}), (\d{4})", label)
    return "%s-%02d-%02d" % (m.group(3), MONTHS.index(m.group(1).lower()) + 1, int(m.group(2))) if m else ""


def money(n):
    return "{:,.2f}".format(n)


def parse_home(html):
    """lottopcso.com front page: every game's latest result (with date, jackpot, winners) and the jackpot-estimate table."""
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = unescape(re.sub(r"<[^>]+>", "\n", html))
    items, est = [], {}
    for lab, game in LOTTO_LABEL.items():
        m = re.search(re.escape(lab) + r"\s+" + DATE_RE + r"\s+Winning Combination\s+([\d\-]+)\s+Jackpot Prize\s+\W{0,3}([\d,]+(?:\.\d+)?)\s+Jackpot Winner[^\n]*\s+(\d+)", text)
        if m:
            nums = m.group(2).split("-")
            if len(nums) == 6:
                items.append((game, {"numbers": nums, "prize": m.group(3), "winners": int(m.group(4))}, iso(m.group(1))))
    for lab, game, n in (("4D Lotto", "4D Lotto", 4), ("6D Lotto", "6D Lotto", 6)):
        m = re.search(re.escape(lab) + r"\s+" + DATE_RE + r"\s+9:00 PM\s+([\d\-]+)\s+First Prize(?:\s+\W{0,3}([\d,]+(?:\.\d+)?))?", text)
        if m and len(m.group(2).split("-")) == n:
            items.append((game, {"numbers": m.group(2).split("-"), "prize": m.group(3) or ""}, iso(m.group(1))))
    for lab, pref, prize, n in (("3D Lotto", "Swertres", "4,500", 3), ("2D Lotto", "2D", "4,000", 2)):
        m = re.search(r"(?<![\w/])" + lab + r"\s+" + DATE_RE, text)
        if m:
            for hr, ap, nums in re.findall(r"(\d{1,2}):00\s*([AP]M)\W*?(\d+(?:-\d+)+)", text[m.end():m.end() + 300]):
                if len(nums.split("-")) == n:
                    items.append(("%s %d%s" % (pref, int(hr), ap), {"numbers": nums.split("-"), "prize": prize}, iso(m.group(1))))
    k = text.find("Major Games Jackpot Prize")
    if k >= 0:
        for lab, game in LOTTO_LABEL.items():
            m = re.search(re.escape(lab) + r"\s+\W{0,3}([\d,]+(?:\.\d+)?)\s*(Million|Billion)?\s+" + DATE_RE, text[k:k + 2500])
            if m:
                v = float(m.group(1).replace(",", "")) * (1e6 if m.group(2) == "Million" else 1e9 if m.group(2) == "Billion" else 1)
                est[game] = (v, iso(m.group(3)))
    return items, est


def build_estimates(latest, table, last):
    """Best guess of each game's NEXT jackpot: official estimate if newer than the last draw, else rollover or reset."""
    out = {}
    for g, floor in MIN_JACKPOT.items():
        rec = latest.get(g)
        if g in table and (not rec or table[g][1] > rec.get("date", "")):
            out[g] = money(table[g][0])
        elif rec and rec.get("winners") is not None and rec["winners"] > 0:
            out[g] = money(floor)          # someone won: back to the starting jackpot
        elif rec:
            out[g] = rec["prize"]          # nobody won: it only goes up from here
        elif g in last:
            out[g] = last[g]
    return out


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def overrides():
    """Optional: type 'Ultra Lotto 6/58=250,000,000' lines in jackpots.txt to set an estimate by hand."""
    o = {}
    try:
        for line in open("jackpots.txt", encoding="utf-8"):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                o[k.strip()] = v.strip()
    except Exception:
        pass
    return o


IMG = (".jpg", ".jpeg", ".png", ".webp")
GAMEKEYS = [("ultra", "ultra"), ("658", "ultra"), ("grand", "grand"), ("655", "grand"), ("super", "super"), ("649", "super"),
            ("mega", "mega"), ("645", "mega"), ("642", "lotto642"), ("6d", "6d"), ("6digit", "6d"), ("4d", "4d"), ("4digit", "4d"),
            ("3d", "3d"), ("swertres", "3d"), ("2d", "2d"), ("ez2", "2d")]


DAYNAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def img_size(p):
    try:
        with open(p, "rb") as f:
            d = f.read(65536)
        if d[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", d[16:24])
        if d[:2] == b"\xff\xd8":
            i = 2
            while i < len(d) - 9:
                if d[i] != 0xFF:
                    i += 1
                    continue
                if d[i + 1] in (0xC0, 0xC1, 0xC2):
                    hh, ww = struct.unpack(">HH", d[i + 5:i + 9])
                    return ww, hh
                i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    except Exception:
        pass
    return 0, 0


def media(wd=0):
    """Finds your pictures: ads 01-08, the cover, game logos, PCSO and Lottomatik logos."""
    root, ads, intro, glogos, logo, sched = "tv display", [], "", {}, {}, ""
    link = lambda *p: "/".join(quote(x) for x in p)
    try:
        for f in sorted(os.listdir(root)):
            stem, ext = os.path.splitext(f)
            if os.path.isfile(os.path.join(root, f)) and ext.lower() in IMG and re.match(r"0[1-8]", stem):
                ads.append(link(root, f))
        for d in sorted(os.listdir(root)):
            p = os.path.join(root, d)
            if not os.path.isdir(p):
                continue
            files = [f for f in sorted(os.listdir(p)) if os.path.splitext(f)[1].lower() in IMG]
            if "cover" in d.lower() and files and not intro:
                intro = link(root, d, files[0])
            if "logo" in d.lower():
                for f in files:
                    n = re.sub(r"[^a-z0-9]", "", os.path.splitext(f)[0].lower())
                    for k, v in GAMEKEYS:
                        if k in n:
                            glogos.setdefault(v, link(root, d, f))
                            break
    except Exception:
        pass
    try:   # unzip "Today's Draw" the first time, then find today's picture by weekday name
        for f in os.listdir(root):
            if f.lower().endswith(".zip") and "today" in f.lower():
                dest = os.path.join(root, "_unzipped_" + os.path.splitext(f)[0])
                if not os.path.isdir(dest):
                    zipfile.ZipFile(os.path.join(root, f)).extractall(dest)
        cands = []
        for dp, _, fs in os.walk(root):
            if "today" in dp.lower() or "_unzipped_" in dp.lower():
                for f in sorted(fs):
                    if DAYNAMES[wd] in f.lower() and os.path.splitext(f)[1].lower() in IMG:
                        w, hh = img_size(os.path.join(dp, f))
                        cands.append((abs((w / hh if hh else 9) - 16 / 9), os.path.join(dp, f)))
        if cands:   # prefer the 16:9 picture when both sizes are present
            sched = "/".join(quote(x) for x in min(cands)[1].split(os.sep))
    except Exception:
        pass
    for base in ("logos", root):
        for dp, _, fs in os.walk(base):
            for f in sorted(fs):
                n = f.lower()
                if os.path.splitext(n)[1] in IMG:
                    for k in ("pcso", "lottomatik", "business"):
                        if k in n and (k not in logo or n.endswith(".png")):
                            logo[k] = "/".join(quote(x) for x in os.path.join(dp, f).split(os.sep))
    return ads, intro or "assets/cover.png", glogos, logo, sched


def prev_day(now, state):
    """Yesterday's results (fetched once and remembered)."""
    d = now - timedelta(days=1)
    key, old = d.strftime("%Y-%m-%d"), state.get("prev", {})
    res = old.get("results", {}) if old.get("date") == key else {}
    if not res:
        try:
            res = parse(fetch(source_url(d)))
        except Exception as ex:
            print("Could not read yesterday's page:", ex)
    return {"date": key, "today": [g for g, dd in SCHEDULE.items() if d.weekday() in dd], "results": res}


def save_json(path, obj):
    """Write a json file only if something other than the 'updated' clock changed."""
    strip = lambda d: {k: v for k, v in d.items() if k != "updated"} if isinstance(d, dict) else d
    if os.path.exists(path) and strip(load(path, None)) == strip(obj):
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)


def update():
    now = datetime.now(PH)
    today = now.strftime("%Y-%m-%d")
    wd = now.weekday()
    prev, state = load("results.json", {}), load("state.json", {})
    results = prev.get("results", {}) if prev.get("date") == today else {}
    try:
        got = parse(fetch(source_url(now)))
        results.update(got)
        print(now.strftime("%H:%M"), "OK - found:", ", ".join(got) or "nothing yet")
    except Exception as ex:
        print(now.strftime("%H:%M"), "Could not read results page:", ex)
    home_items, home_est = [], {}
    try:
        home_items, home_est = parse_home(fetch(HOME_URL))
        for g, rec, d in home_items:
            if d == today:
                if g in results and results[g].get("numbers") != rec["numbers"]:
                    print("   CHECK: sources disagree on", g)
                results[g] = dict(results.get(g, {}), **rec)
        print("   lottopcso front page:", ", ".join(g for g, r, d in home_items if d == today) or "nothing new today")
    except Exception as ex:
        print("   lottopcso front page: cannot reach (%s)" % str(ex)[:70])
    for url, pref, prize, cnt in LP_PAGES:   # live sources for 2D and 3D (first one that answers wins)
        kind = "swertres" if pref == "Swertres" else "ez2"
        for name, get in (("lottopcso", lambda: parse_lp(fetch(url), now, pref, prize, cnt)),
                          ("philnews", lambda: parse_pn(fetch(pn_url(now, kind)), pref, prize, cnt))):
            try:
                live = get()
                results.update(live)
                print("   %s %s: %s" % (pref, name, ", ".join(k.split()[-1] for k in live) or "page ok, nothing posted yet"))
            except Exception as ex:
                print("   %s %s: cannot reach (%s)" % (pref, name, str(ex)[:70]))
    apply_manual(results, today, state)
    state["prev"] = prev_day(now, state)
    last = state.get("last", {})
    latest = state.get("latest", {})   # the most recent result ever seen for every game and time slot

    def absorb(res, date):
        for g, r in res.items():
            if r.get("numbers") and (g not in latest or latest[g].get("date", "") <= date):
                latest[g] = dict(r, date=date)

    absorb(state["prev"].get("results", {}), state["prev"].get("date", ""))
    for g, rec, d in home_items:
        absorb({g: rec}, d)
    absorb(results, today)
    for g, r in results.items():
        if g in SCHEDULE:
            last[g] = r["prize"]
    allkeys = list(SCHEDULE) + DIGITS
    if state.get("seeded") != today and not (all(g in last for g in SCHEDULE) and all(g in latest for g in allkeys)):
        for back in range(1, 12):   # look back a few days so nothing is ever blank
            if all(g in last for g in SCHEDULE) and all(g in latest for g in allkeys):
                break
            d = now - timedelta(days=back)
            try:
                for g, r in parse(fetch(source_url(d))).items():
                    if g in SCHEDULE and g not in last:
                        last[g] = r["prize"]
                    if g not in latest and r.get("numbers"):
                        latest[g] = dict(r, date=d.strftime("%Y-%m-%d"))
            except Exception:
                pass
    state["seeded"], state["last"], state["latest"] = today, last, latest
    save_json("state.json", state)
    est = dict(last)
    est.update(build_estimates(latest, home_est, last))
    est.update(overrides())
    ads, intro, glogos, logo, sched = media(wd)
    data = {"ads": ads, "intro": intro, "sched": sched, "prev": state["prev"], "latest": latest, "glogos": glogos, "logo": logo, "date": today, "label": now.strftime("%A, %B %d, %Y").upper(),
            "updated": now.strftime("%H:%M:%S"),
            "today": [g for g, d in SCHEDULE.items() if wd in d],
            "next": {"day": (now + timedelta(days=1)).strftime("%A").upper(),
                     "games": [g for g, d in SCHEDULE.items() if (wd + 1) % 7 in d and "/" in g]},
            "results": results, "estimates": est}
    save_json("results.json", data)
    return data


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def chrome_path():
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.exists(p):
                return p
    return None


def text_of(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


def sources_report():
    """Tries every website from THIS computer and shows what it can read (paste the result to Claude)."""
    import subprocess
    sites = [("PCSO official", "https://www.pcso.gov.ph/"), ("PCSO results search", "https://www.pcso.gov.ph/SearchLottoResult.aspx"),
             ("LottoMatik", "https://lottomatik.com/lotto-results"), ("lottopcso", "https://www.lottopcso.com/ez2-result-today/"),
             ("philnews", "https://philnews.ph/pcso-lotto-result/ez2-result/"), ("GMA", "https://www.gmanetwork.com/news/lotto/")]
    lines = []
    def out(s):
        print(s)
        lines.append(s)
    pat = re.compile(r".{0,45}(?:2:00\s*PM|\b2\s*PM|2PM).{0,90}", re.I)
    for name, url in sites:
        out("\n== %s  %s" % (name, url))
        txt = ""
        try:
            html = fetch(url)
            txt = text_of(html)
            out("  plain download: OK, %d bytes" % len(html))
        except Exception as ex:
            out("  plain download: FAILED (%s)" % str(ex)[:60])
        if not pat.search(txt):
            c = chrome_path()
            if not c:
                out("  Chrome not found")
            else:
                try:
                    dom = subprocess.run([c, "--headless=new", "--disable-gpu", "--dump-dom", "--virtual-time-budget=12000", url],
                                         capture_output=True, text=True, timeout=80).stdout
                    out("  seen through Chrome: %d bytes" % len(dom))
                    txt = text_of(dom)
                except Exception as ex:
                    out("  Chrome view failed (%s)" % str(ex)[:50])
        for s in pat.findall(txt)[:4]:
            out("  sample: " + s.strip())
    with open("sources-report.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def wait_after(data, now):
    """Seconds to wait before the next check: often while a draw's results are due, rarely otherwise."""
    m = now.hour * 60 + now.minute
    res, today = data.get("results", {}), data.get("today", [])
    windows = [((14 * 60 + 5, 15 * 60 + 30), ["Swertres 2PM", "2D 2PM"]),
               ((17 * 60 + 5, 18 * 60 + 30), ["Swertres 5PM", "2D 5PM"]),
               ((21 * 60 + 5, 22 * 60 + 45), ["Swertres 9PM", "2D 9PM"] + list(today))]
    for (a, b), need in windows:
        if a <= m <= b:
            return 600 if all(g in res for g in need) else 90   # got them all: relax; else keep trying
    return 900   # quiet time: a light check every 15 minutes


def minutes_to_next_window(now):
    m = now.hour * 60 + now.minute
    for a in (14 * 60 + 5, 17 * 60 + 5, 21 * 60 + 5):
        if 0 < a - m <= 20:
            return a - m
    return None


def git_push(msg):
    import subprocess
    run = lambda *a: subprocess.run(a, capture_output=True, text=True)
    run("git", "config", "user.name", "LottoSwerte bot")
    run("git", "config", "user.email", "bot@users.noreply.github.com")
    run("git", "add", "results.json", "state.json", "manual-results.txt")
    if run("git", "diff", "--cached", "--quiet").returncode == 0:
        return False
    run("git", "commit", "-m", msg)
    branch = run("git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
    for _ in range(4):
        run("git", "pull", "--rebase", "--autostash", "origin", branch)
        if run("git", "push", "origin", "HEAD").returncode == 0:
            print("  published:", msg)
            return True
        time.sleep(5)
    print("  could not publish this time")
    return False


def cloud(max_minutes=55):
    """For GitHub: check around draw times, publish whenever something new arrives, then stop."""
    end = time.time() + max_minutes * 60
    while True:
        try:
            data = update()
        except Exception as ex:
            print("Update problem:", ex)
            data = None
        now = datetime.now(PH)
        git_push("results " + now.strftime("%b %d %H:%M"))
        wait = wait_after(data, now) if data else 120
        if wait >= 600:   # nothing more due right now
            ahead = minutes_to_next_window(now)
            if ahead is None:
                break
            wait = ahead * 60 + 30
        if time.time() + wait > end:
            break
        time.sleep(wait)


def loop():
    while True:
        data, today0 = None, datetime.now(PH).strftime("%Y-%m-%d")
        try:
            data = update()
        except Exception as ex:   # never let the helper stop
            print("Update problem (will retry):", ex)
        wait = wait_after(data, datetime.now(PH)) if data else 120
        t0 = time.time()
        while time.time() - t0 < wait:
            time.sleep(15)
            if datetime.now(PH).strftime("%Y-%m-%d") != today0:   # new day: refresh right away
                break


if __name__ == "__main__":
    if "sources" in sys.argv:
        sources_report()
        sys.exit()
    if "cloud" in sys.argv:
        cloud()
        sys.exit()
    if "once" in sys.argv:
        update()
        sys.exit()
    if "test" in sys.argv:
        d = update()
        print(json.dumps(d, indent=1))
        print("\nTODAY'S DRAW PICTURE:", d.get("sched") or "NOT FOUND")
        try:
            print("Folders inside 'tv display':", [x for x in os.listdir("tv display")])
        except Exception as ex:
            print("Cannot open 'tv display' folder:", ex)
        sys.exit()
    threading.Thread(target=loop, daemon=True).start()
    print("LottoSwerte running. Open http://localhost:%d/display.html  (close this window to stop)" % PORT)
    ThreadingHTTPServer(("", PORT), Quiet).serve_forever()
