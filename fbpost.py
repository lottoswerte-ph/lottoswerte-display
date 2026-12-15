"""LottoSwerte Facebook poster. Usage: python fbpost.py [auto|results|today|jackpot] [--dry]
Reads results.json, makes the poster picture, posts it to the Facebook Page.
Secrets come from the environment: FB_PAGE_TOKEN, FB_PAGE_ID. Never printed."""
import json, os, sys, datetime, urllib.request, urllib.parse, uuid
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "fb-posted.json")
NOTICE = "Independent results page. Not affiliated with PCSO. For information only. 18+ Play responsibly."
ORDER = ["Lotto 6/42", "Mega Lotto 6/45", "Super Lotto 6/49", "Grand Lotto 6/55", "Ultra Lotto 6/58"]

def num(v):
    try: return float(str(v or "0").replace(",", ""))
    except ValueError: return 0.0

def money(v): return "{:,.2f}".format(num(v))

def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d

def now_manila(): return datetime.datetime.now(ZoneInfo("Asia/Manila"))

def pick_mode(now, state=None):
    """Which poster is due now? Windows (Manila): Today 7:30-10:00, Ad 11:00-14:00, Jackpot 14:00-17:00, Results 21:00-23:00."""
    state = state or {}
    today = now.date().isoformat(); t = now.hour * 60 + now.minute
    if 7 * 60 + 30 <= t < 10 * 60 and state.get("today") != today: return "today"
    if 11 * 60 <= t < 14 * 60 and ad_due(state, today): return "ad"
    if 14 * 60 <= t < 17 * 60 and state.get("jackpot") != today: return "jackpot"
    if 21 * 60 <= t < 23 * 60 and state.get("results") != today: return "results"
    return None

def ad_due(state, today):
    if state.get("ad") == today: return False
    if not state.get("ad"): return True
    return (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(state["ad"])).days >= 2

def results_ready(D, wait_extra=True):
    """All lotto games + 2D/3D 9 PM must be in. 4D/6D are waited for only until about 11 PM."""
    date, L, today = D["date"], D.get("latest", {}), D.get("today", [])
    def got(g): return bool(L.get(g) and L[g].get("date") == date)
    for g in today:
        if g in ("4D Lotto", "6D Lotto") and not wait_extra: continue
        if not got(g): return False
    return got("2D 9PM") and got("Swertres 9PM")

AD_CAPTIONS = {
 1: "📢 Follow LottoSwerte for daily lotto results!\n\nFind today's draws, jackpot estimates and the winning numbers right after every draw.\n\n" + NOTICE + "\n\n#LottoSwerte #LottoResults #PCSO #Lotto",
 2: "🎟️ Looking for your lotto tickets? Visit Aeroventures Business Center, a PCSO authorized agent.\n\nLotto, 2D, 3D, 4D and 6D. 18+ Play responsibly.\n\n" + NOTICE + "\n\n#LottoSwerte #PCSO #Lotto",
 3: "🎯 Lotto is for entertainment. Keep it fun, play within your budget, and remember it is for 18+ only.\n\n" + NOTICE + "\n\n#PlayResponsibly #LottoSwerte #PCSO",
 4: "🗓️ Your weekly PCSO draw schedule:\n• 2D & 3D: 2 PM, 5 PM, 9 PM daily\n• 4D: Mon, Wed, Fri at 9 PM\n• 6D: Tue, Thu, Sat at 9 PM\n• Lotto 6/42: Tue, Thu, Sat\n• Mega Lotto 6/45: Mon, Wed, Fri\n• Super Lotto 6/49: Tue, Thu, Sun\n• Grand Lotto 6/55: Mon, Wed, Sat\n• Ultra Lotto 6/58: Tue, Fri, Sun\n\nLotto games draw at 9 PM.\n\n" + NOTICE + "\n\n#LottoSwerte #PCSO #Lotto",
}

def caption(mode, D, ad=1):
    if mode == "ad": return AD_CAPTIONS[ad]
    pretty = datetime.date.fromisoformat(D["date"]).strftime("%B %d, %Y").replace(" 0", " ")
    wd = datetime.date.fromisoformat(D["date"]).strftime("%A").upper()
    if mode == "results":
        return ("📢 LOTTO RESULTS — " + pretty.upper() + "\n\n"
                "Here are the winning numbers from today's PCSO draws.\n\n"
                "Results are released by PCSO on its official live draw. Always verify with PCSO (www.pcso.gov.ph) before claiming.\n\n"
                + NOTICE + " No bets taken.\n\n#LottoSwerte #LottoResults #PCSO #Lotto #Swertres #2DLotto")
    t = D.get("today", [])
    lotto = [g for g in ORDER if g in t]
    extra = [g for g in ("4D Lotto", "6D Lotto") if g in t]
    if mode == "today":
        lines = ["🗓️ TODAY'S DRAW — " + wd + ", " + pretty.upper(), "", "Here are today's scheduled PCSO draws:",
                 "• 2D & 3D Lotto: 2 PM, 5 PM, 9 PM"]
        if extra: lines.append("• " + extra[0] + ": 9 PM")
        if lotto: lines.append("• " + ", ".join(lotto) + ": 9 PM")
        lines += ["", "Results will be posted here after the draws.", "", NOTICE, "", "#LottoSwerte #TodaysDraw #PCSO #Lotto"]
        return "\n".join(lines)
    est = D.get("estimates", {})
    g = max([x for x in lotto if num(est.get(x))], key=lambda x: num(est[x]), default="Ultra Lotto 6/58")
    return ("💰 " + g + " jackpot estimate: PHP " + money(est.get(g)) + "\nDraw tonight at 9:00 PM.\n\n"
            "Jackpot amounts are estimates and may change. Check PCSO for official figures: www.pcso.gov.ph\n\n"
            + NOTICE + "\n\n#LottoSwerte #Jackpot #PCSO #Lotto")

def make_poster(mode, D, out):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1350})
        pg.goto("file://" + os.path.join(HERE, "poster.html"))
        pg.wait_for_timeout(800)
        pg.evaluate("Promise.all([document.fonts.load('80px Anton'),document.fonts.load('900 20px Montserrat'),document.fonts.load('italic 800 20px Montserrat')])")
        pg.wait_for_timeout(500)
        pg.evaluate("([D,m])=>{window.render(D,m)}", [D, mode])
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=out)
        b.close()

def _call(url, fields, files=None):
    bd = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bd, k, v)).encode("utf-8"))
    for k, (fn, data) in (files or {}).items():
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: image/png\r\n\r\n' % (bd, k, fn)).encode())
        parts.append(data); parts.append(b"\r\n")
    parts.append(("--%s--\r\n" % bd).encode())
    req = urllib.request.Request(url, data=b"".join(parts), headers={"Content-Type": "multipart/form-data; boundary=" + bd})
    try:
        with urllib.request.urlopen(req, timeout=90) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            er = json.loads(raw)["error"]
            raise RuntimeError("code %s subcode %s type %s: %s (trace %s)" % (er.get("code"), er.get("error_subcode"), er.get("type"), er.get("message"), er.get("fbtrace_id")))
        except (ValueError, KeyError):
            raise RuntimeError("HTTP %s: %s" % (e.code, raw[:300]))

def recently_posted(message):
    """True if the page already shows a post that starts with the same first line in the last 20 hours."""
    try:
        q = urllib.parse.urlencode({"fields": "message,created_time", "limit": "20", "access_token": os.environ["FB_PAGE_TOKEN"]})
        with urllib.request.urlopen("https://graph.facebook.com/v21.0/%s/posts?%s" % (os.environ["FB_PAGE_ID"], q), timeout=30) as r:
            posts = json.loads(r.read()).get("data", [])
        first = message.split("\n")[0].strip()
        now = datetime.datetime.now(datetime.timezone.utc)
        for p in posts:
            m = (p.get("message") or "").split("\n")[0].strip()
            t = datetime.datetime.strptime(p["created_time"], "%Y-%m-%dT%H:%M:%S%z")
            if m == first and (now - t).total_seconds() < 20 * 3600: return True
    except Exception as e:
        print("Could not check recent posts (continuing):", e)
    return False

def post_photo(path, message, publish):
    import time
    token, page = os.environ["FB_PAGE_TOKEN"], os.environ["FB_PAGE_ID"]
    with open(path, "rb") as f: img = f.read()
    base = "https://graph.facebook.com/v21.0/%s/" % page
    if not publish:
        return _call(base + "photos", {"message": message, "published": "false", "access_token": token}, {"source": ("poster.png", img)})
    err = None
    for i in range(3):                      # way 1: normal one-step post, up to 3 tries
        try:
            return _call(base + "photos", {"message": message, "published": "true", "access_token": token}, {"source": ("poster.png", img)})
        except RuntimeError as e:
            err = e; print("Try %d failed: %s" % (i + 1, e)); time.sleep(20)
    try:                                    # way 2: upload hidden, then publish it on the feed
        up = _call(base + "photos", {"published": "false", "access_token": token}, {"source": ("poster.png", img)})
        return _call(base + "feed", {"message": message, "attached_media[0]": json.dumps({"media_fbid": up["id"]}), "access_token": token})
    except RuntimeError as e:
        raise SystemExit("Facebook refused the post. One-step: %s | Two-step: %s" % (err, e))

def _out(k, v):
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as fh: fh.write("%s=%s\n" % (k, v))

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    test = "--test" in sys.argv          # posts hidden (only page admins see it)
    mode = args[0] if args else "auto"
    now = now_manila()
    D = load(os.path.join(HERE, "results.json"), None)
    if not D: raise SystemExit("results.json not found")
    for a in sys.argv:                        # catch-up: python fbpost.py results --date=2026-12-14
        if a.startswith("--date="):
            D["date"] = a[7:]
            D["today"] = [g for g in ORDER + ["4D Lotto", "6D Lotto"] if D.get("latest", {}).get(g, {}).get("date") == D["date"]]
    forced = mode != "auto"
    state_pre = load(STATE, {})
    if mode == "auto":
        mode = pick_mode(now, state_pre)
        if not mode: print("SKIP: nothing due right now."); _out("go", "no"); return
    state = load(STATE, {})
    today = now.date().isoformat()
    if not forced:
        if D["date"] != today: print("SKIP: results.json is not for today yet (%s). Waiting." % D["date"]); _out("go", "no"); return
        if state.get(mode) == today: print("SKIP:", mode, "already posted today."); _out("go", "no"); return
        if mode == "ad" and state.get("ad") and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(state["ad"])).days < 2:
            print("SKIP: last ad was posted less than 2 days ago."); _out("go", "no"); return
        if mode == "results" and not results_ready(D, wait_extra=(now.hour * 60 + now.minute) < 22 * 60 + 37):
            print("SKIP: results not complete yet. Will retry."); _out("go", "no"); return
    if "--check" in sys.argv:
        print("GO:", mode); _out("go", "yes"); return
    ad = int(state.get("ad_next", 1)) if mode == "ad" else 1
    for a in sys.argv:
        if a.startswith("--ad="): ad = int(a[5:])
    out = os.path.join(HERE, "poster-%s.png" % mode)
    make_poster("ad%d" % ad if mode == "ad" else mode, D, out)
    msg = caption(mode, D, ad)
    if dry:
        print("DRY RUN. Picture saved:", out); print(msg); return
    if not forced and not test and recently_posted(msg):
        print("SKIP: this post is already on the page.")
        state[mode] = today
        if mode == "ad": state["ad_next"] = ad % 4 + 1
        with open(STATE, "w") as fh: json.dump(state, fh, indent=1)
        return
    res = post_photo(out, msg, publish=not test)
    print("Posted OK:", mode, "(hidden test)" if test else "(public)", "id", res.get("post_id") or res.get("id"))
    if not forced and not test:
        state[mode] = today
        if mode == "ad": state["ad_next"] = ad % 4 + 1
        with open(STATE, "w") as f: json.dump(state, f, indent=1)

if __name__ == "__main__": main()
