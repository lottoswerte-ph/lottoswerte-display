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

def pick_mode(now):
    h = now.hour
    if 6 <= h < 10: return "today"
    if 14 <= h < 19: return "jackpot"
    if h >= 21: return "results"
    return None

def results_ready(D, wait_extra=True):
    """All lotto games + 2D/3D 9 PM must be in. 4D/6D are waited for only until about 11 PM."""
    date, L, today = D["date"], D.get("latest", {}), D.get("today", [])
    def got(g): return bool(L.get(g) and L[g].get("date") == date)
    for g in today:
        if g in ("4D Lotto", "6D Lotto") and not wait_extra: continue
        if not got(g): return False
    return got("2D 9PM") and got("Swertres 9PM")

def caption(mode, D):
    pretty = datetime.date.fromisoformat(D["date"]).strftime("%B %d, %Y").replace(" 0", " ")
    wd = datetime.date.fromisoformat(D["date"]).strftime("%A").upper()
    if mode == "results":
        late = [g for g in ("4D Lotto", "6D Lotto") if g in D.get("today", []) and not (D["latest"].get(g) and D["latest"][g].get("date") == D["date"])]
        note = ("\n\nThe " + late[0] + " result is not on this poster yet. Please check PCSO for it." if late else "")
        return ("📢 LOTTO RESULTS — " + pretty.upper() + "\n\n"
                "Here are the winning numbers from today's PCSO draws." + note + "\n\n"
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
    if mode == "auto":
        mode = pick_mode(now)
        if not mode: print("Not a posting time. Nothing to do."); return
    state = load(STATE, {})
    today = now.date().isoformat()
    if not forced:
        if D["date"] != today: print("results.json is not for today yet (%s). Waiting." % D["date"]); return
        if state.get(mode) == today: print(mode, "already posted today."); return
        if mode == "results" and not results_ready(D, wait_extra=(now.hour * 60 + now.minute) < 23 * 60 + 7):
            print("Results not complete yet. Will retry."); return
    out = os.path.join(HERE, "poster-%s.png" % mode)
    make_poster(mode, D, out)
    msg = caption(mode, D)
    if dry:
        print("DRY RUN. Picture saved:", out); print(msg); return
    res = post_photo(out, msg, publish=not test)
    print("Posted OK:", mode, "(hidden test)" if test else "(public)", "id", res.get("post_id") or res.get("id"))
    if not forced and not test:
        state[mode] = today
        with open(STATE, "w") as f: json.dump(state, f, indent=1)

if __name__ == "__main__": main()
