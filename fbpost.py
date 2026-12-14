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

def results_ready(D):
    date, L, today = D["date"], D.get("latest", {}), D.get("today", [])
    for g in today:
        if not (L.get(g) and L[g].get("date") == date): return False
    for k in ("2D 9PM", "Swertres 9PM"):
        if not (L.get(k) and L[k].get("date") == date): return False
    return True

def caption(mode, D):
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
        pg.evaluate("([D,m])=>{window.render(D,m)}", [D, mode])
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=out)
        b.close()

def post_photo(path, message, publish):
    token, page = os.environ["FB_PAGE_TOKEN"], os.environ["FB_PAGE_ID"]
    bd = uuid.uuid4().hex
    parts = []
    for k, v in (("message", message), ("published", "true" if publish else "false"), ("access_token", token)):
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bd, k, v)).encode("utf-8"))
    with open(path, "rb") as f: img = f.read()
    parts.append(('--%s\r\nContent-Disposition: form-data; name="source"; filename="poster.png"\r\nContent-Type: image/png\r\n\r\n' % bd).encode())
    parts.append(img); parts.append(("\r\n--%s--\r\n" % bd).encode())
    req = urllib.request.Request("https://graph.facebook.com/v21.0/%s/photos" % page, data=b"".join(parts),
                                 headers={"Content-Type": "multipart/form-data; boundary=" + bd})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")
        try: msg = json.loads(msg)["error"]["message"]
        except Exception: pass
        raise SystemExit("Facebook refused the post: " + msg)

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    test = "--test" in sys.argv          # posts hidden (only page admins see it)
    mode = args[0] if args else "auto"
    now = now_manila()
    D = load(os.path.join(HERE, "results.json"), None)
    if not D: raise SystemExit("results.json not found")
    forced = mode != "auto"
    if mode == "auto":
        mode = pick_mode(now)
        if not mode: print("Not a posting time. Nothing to do."); return
    state = load(STATE, {})
    today = now.date().isoformat()
    if not forced:
        if D["date"] != today: print("results.json is not for today yet (%s). Waiting." % D["date"]); return
        if state.get(mode) == today: print(mode, "already posted today."); return
        if mode == "results" and not results_ready(D): print("Results not complete yet. Will retry."); return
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
