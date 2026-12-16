#!/usr/bin/env python3
"""Bills — standalone bill-pay app. Flat, list-style, mobile-first.
Features: password login, upload (image/PDF, client-side compression, OCR auto-label),
queue + paid archive, search, paid toggle, delete, image/PDF serving.
Data: ./data (created on first run, gitignored)."""
import os, re, json, time, html, hmac, hashlib, secrets, subprocess, mimetypes
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote, unquote_plus

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
BILLPAY_DB = os.path.join(DATA, "billpay.json")
BILLPAY_DIR = os.path.join(DATA, "billpay")
COOKIE = "bills_session"
SECRET_FILE = os.path.join(DATA, ".session_secret")

def _pw():
    """Master password. On first run, read $PAYER_PW or generate one and print it."""
    os.makedirs(DATA, exist_ok=True)
    f = os.path.join(DATA, "share.json")
    if os.path.exists(f):
        return json.load(open(f))["pw"]
    pw = os.environ.get("PAYER_PW", "")
    if not pw:
        pw = secrets.token_urlsafe(9)
        print(f"\n  Payer first run — your admin password is: {pw}\n"
              f"  (Set PAYER_PW env var to choose your own next time.)\n")
    json.dump({"pw": pw}, open(f, "w"))
    return pw

PW = _pw()

def _secret():
    if os.path.exists(SECRET_FILE):
        return open(SECRET_FILE, "rb").read()
    s = os.urandom(32)
    open(SECRET_FILE, "wb").write(s)
    os.chmod(SECRET_FILE, 0o600)
    return s

SECRET = _secret()

PAYER_SESSIONS = set()   # tokens issued via per-user payer logins (non-admin sessions)

USERS_DB = os.path.join(DATA, "users.json")   # [{"id","name","key"}] — extra bill-payer users (per-user link, own password)

def make_token():
    msg = str(int(time.time())).encode()
    sig = hmac.new(SECRET, msg, hashlib.sha256).hexdigest()[:32]
    return f"{msg.decode()}.{sig}"

def load_json(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default

def save_json(path, data):
    tmp = path + ".tmp"
    json.dump(data, open(tmp, "w"), indent=1)
    os.replace(tmp, path)

IMG_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
             ".gif": "image/gif", ".webp": "image/webp", ".heic": "image/heic"}

# ---------------------------------------------------------------- OCR label
def auto_label(img_path):
    try:
        out = subprocess.run(["tesseract", img_path, "stdout", "--psm", "1"],
                             capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return None
    lines = []
    for l in out.splitlines():
        l = l.strip()
        letters = sum(c.isalpha() for c in l)
        digits = sum(c.isdigit() for c in l)
        if 5 <= len(l) <= 60 and letters >= 5 and digits <= 2 \
           and letters / max(len(l), 1) >= 0.65:
            lines.append(l)
    def score(l):
        caps = len(re.findall(r"\b[A-Z][a-z]{2,}", l))
        junk = len(re.findall(r"[^A-Za-z0-9 .,&'\-]", l))
        return caps * 2 - junk
    lines.sort(key=score, reverse=True)
    return lines[0][:60] if lines else None

# ---------------------------------------------------------------- design
CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
:root {
  --bg:#0f0f0e; --panel:#1a1a18; --ink:#ece9e2; --mut:#a8a49c; --faint:#6a6862;
  --line:#2a2a27; --acc:#f5d547; --accent-ink:#2a2011; --danger:#e07a5f;
}
html { -webkit-text-size-adjust:100%; height:100%; }
body { background:var(--bg); color:var(--ink); font:16px/1.55 -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
  height:100vh; overflow:hidden; -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; }
a { color:var(--ink); text-decoration:none; }
/* top bar (removed — logo lives on slide 1) */
.top { display:none; }
/* hero logo on first slide */
.herologo { width:min(86vw, 480px); max-height:24vh; object-fit:contain; display:block; margin:0 auto 24px; }
/* scroll deck — flywheel: JS physics coasts, snaps to slide at rest */
.deck { position:absolute; inset:0; overflow-y:scroll; -webkit-overflow-scrolling:touch;
  --sh:max(38vh, 300px);
  padding-top:max(0px, calc((100vh - var(--sh))/2));
  padding-bottom:max(0px, calc((100vh - var(--sh))/2)); }
.deck::-webkit-scrollbar { display:none; }
.deck { scrollbar-width:none; }
.slide { height:var(--sh, 56vh); scroll-snap-align:start;
  display:flex; flex-direction:column; justify-content:center; align-items:center;
  padding:calc(env(safe-area-inset-top, 0px) + 10px) 24px 10px; will-change:transform,opacity; }
/* drop-a-bill slide */
.drop { width:100%; max-width:420px; border:2px dashed #3a3a36; border-radius:20px; padding:70px 24px;
  text-align:center; color:var(--mut); background:var(--panel); cursor:pointer;
  transition:border-color .15s, background .15s, transform .12s; }
.drop:active { transform:scale(.97); }
.drop.over { border-color:var(--acc); color:var(--ink); background:#221f10; }
.drop b { color:var(--ink); font-size:17px; }
.drop .droparrow { font-size:34px; color:var(--faint); display:block; margin-bottom:10px; }
.drop .hint { display:block; margin-top:8px; font-size:13px; color:var(--faint); }
input[type=file] { display:none; }
/* bill slides — tight */
.billcard { position:relative; width:100%; max-width:200px; user-select:none; -webkit-user-select:none; }
.billcard .shot { width:100%; height:min(22vh, 190px); object-fit:cover; object-position:top;
  border-radius:10px; border:1px solid var(--line); background:#fff; display:block; }
.billcard .meta { margin-top:8px; display:flex; align-items:baseline; justify-content:space-between; gap:8px; }
.billcard .pname { font-size:14px; font-weight:700; letter-spacing:-0.01em; line-height:1.25;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0; }
.billcard .pdate { color:var(--mut); font-size:12px; font-variant-numeric:tabular-nums; flex:none; }
.billcard .pnote { color:var(--mut); font-size:12px; margin-top:2px;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
/* red paid stamp */
.stamp { position:absolute; top:8px; right:6px; transform:rotate(-14deg);
  border:3px solid #d23b2e; color:#d23b2e; font-size:16px; font-weight:900; letter-spacing:.12em;
  padding:1px 8px; border-radius:6px; text-transform:uppercase;
  background:rgba(15,15,14,.25); pointer-events:none; }
/* tap actions */
.billactions { margin-top:10px; display:flex; gap:7px; width:100%; max-width:240px; }
.billactions button { flex:1; background:none; border:1px solid var(--line); color:var(--mut);
  font-size:12px; font-weight:700; padding:8px 0; border-radius:8px; cursor:pointer; letter-spacing:.04em; }
.billactions button.unpay:hover, .billactions button.paidbtn:hover { color:var(--acc); border-color:var(--acc); }
.billactions button.del:hover { color:var(--danger); border-color:var(--danger); }
.empty { color:var(--faint); font-size:14.5px; }
/* hamburger menu */
.hamb { position:fixed; top:calc(env(safe-area-inset-top, 0px) + 12px); right:14px; z-index:200;
  width:40px; height:40px; border:0; background:none; cursor:pointer; padding:8px; }
.hamb span { display:block; height:2px; background:var(--ink); border-radius:2px; margin:4px 0; }
.menu { position:fixed; inset:0; z-index:190; background:rgba(10,10,9,.92); display:none;
  padding-top:calc(env(safe-area-inset-top, 0px) + 64px); }
.menu.open { display:block; }
.menu a { display:block; padding:18px 26px; color:var(--ink); text-decoration:none;
  font-size:18px; font-weight:700; letter-spacing:-0.01em; }
.menu a:active { background:rgba(255,255,255,.06); }
/* sub pages (payment methods, how it works) */
.subwrap { max-width:420px; margin:0 auto; padding:calc(env(safe-area-inset-top, 0px) + 54px) 24px 40px; }
.backlink { position:fixed; top:calc(env(safe-area-inset-top, 0px) + 12px); left:14px; z-index:200;
  color:var(--ink); text-decoration:none; font-size:15px; font-weight:700; padding:8px 10px; }
.subwrap h1 { font-size:22px; letter-spacing:-0.02em; margin:0 0 18px; }
.methodrow { display:flex; align-items:center; gap:14px; padding:10px 0; }
.methodrow img { width:56px; height:36px; object-fit:cover; border-radius:6px; border:1px solid var(--line); background:#fff; }
.methodrow .mname { flex:1; font-size:15px; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.methodrow .del { background:none; border:0; color:var(--faint); font-size:13px; cursor:pointer; padding:6px; }
.methodrow .del:active { color:var(--danger); }
.addmethod { margin-top:18px; width:100%; border:2px dashed #3a3a36; border-radius:16px; padding:34px 20px;
  text-align:center; color:var(--mut); background:var(--panel); cursor:pointer;
  transition:border-color .15s, background .15s; }
.addmethod b { color:var(--ink); font-size:15px; }
.addmethod .hint { display:block; margin-top:6px; font-size:12.5px; color:var(--faint); }
.howcopy { color:var(--mut); font-size:15.5px; line-height:1.55; }
.howcopy p { margin:0 0 14px; }
/* first-time setup (admin only) */
.onboard { position:fixed; left:14px; right:76px; bottom:14px; z-index:180;
  background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px;
  color:var(--ink); box-shadow:0 8px 30px rgba(0,0,0,.5); }
.onboard b { font-size:14.5px; letter-spacing:-0.01em; }
.onboard ul { margin:10px 0 12px; padding-left:18px; color:var(--mut); font-size:13.5px; line-height:1.5; }
.onboard li { margin-bottom:7px; }
.onboard li b { color:var(--ink); }
.onboardbtn { width:100%; background:var(--acc); color:var(--accent-ink); border:0;
  padding:10px 0; font-size:14px; font-weight:800; border-radius:9px; cursor:pointer; }
/* login */
.loginwrap { max-width:340px; margin:16vh auto 0; padding:0 24px; }
.loginlogo { width:100%; max-width:300px; display:block; margin:0 auto 30px; }
body:has(.loginwrap) { background:#f5d547; }
body:has(.loginwrap) .field { background:#fff8dc; color:#3d2314; border-color:#d9b83a; }
body:has(.loginwrap) .field:focus { border-color:#3d2314; box-shadow:0 0 0 3px rgba(61,35,20,.15); }
body:has(.loginwrap) .field::placeholder { color:#a98d3f; }
button.primary.dark { background:#3d2314; color:#f5d547; }
button.primary.dark:hover { filter:brightness(1.15); }
.err { color:#b3402f; font-size:14px; margin-top:12px; }
.field { display:block; width:100%; background:var(--panel); color:var(--ink); border:1px solid var(--line);
  padding:14px 16px; font-size:16px; border-radius:11px; }
.field:focus { outline:none; border-color:var(--acc); box-shadow:0 0 0 3px rgba(245,213,71,.14); }
.field::placeholder { color:var(--faint); }
button.primary { width:100%; margin-top:12px; background:var(--acc); color:var(--accent-ink); border:0;
  padding:14px 24px; font-size:15.5px; font-weight:800; border-radius:11px; cursor:pointer; letter-spacing:.01em; }
button.primary:hover { filter:brightness(1.06); }
.err { color:var(--danger); font-size:14px; margin-top:12px; }
"""

def page(title, body, authed=True):
    return f"""<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name=apple-mobile-web-app-capable content=yes>
<meta name=apple-mobile-web-app-status-bar-style content=black-translucent>
<meta name=apple-mobile-web-app-title content="Payer">
<meta name=theme-color content="#0f0f0e">
<link rel=icon type=image/png href=/static/favicon.png>
<title>{html.escape(title)}</title><style>{CSS}</style></head><body>{body}</body></html>"""

def top_bar():
    return """<header class=top><img class=toplogo src=/static/logo.png alt="Payer — Bills Made Painless"></header>"""

PM_DB = os.path.join(DATA, "payment_methods.json")

def payment_methods_page():
    methods = load_json(PM_DB, [])
    rows = ""
    for mth in methods:
        rows += f"""<div class=methodrow><img src=/pmimg/{mth['id']} alt="">
<div class=mname>{html.escape(mth.get('name','')[:40])}</div>
<form method=post action=/pm-delete/{mth['id']}><button class=del type=submit>Remove</button></form></div>"""
    add = """<form method=post action=/pm-upload enctype=multipart/form-data id=pmform>
<div class=addmethod id=pmadd><b>Add a payment method</b>
<span class=hint>Take a photo of the card or statement</span>
<input type=file name=files id=pmfiles accept=image/* capture=environment></div></form>"""
    if not rows:
        rows = '<p class="howcopy" style="margin-bottom:6px">No payment methods yet.</p>'
    return page("Payment Methods — Payer", f"""<a class=backlink href=/>&#8249; Back</a>
<div class=subwrap><h1>Payment Methods</h1>{rows}{add}</div>
<script>
const pa=document.getElementById('pmadd'), pf=document.getElementById('pmfiles');
pa.onclick=()=>pf.click();
</script>""")

def how_it_works_page():
    return page("How It Works — Payer", f"""<a class=backlink href=/>&#8249; Back</a>
<div class=subwrap><h1>How It Works</h1>
<div class=howcopy>
<p>Paying bills is a colossal time suck.</p>
<p>With Payer you simply snap a pic of a bill, and from there, your AI assistant does the rest. It finds the bill&rsquo;s payment portal and tries your gift/credit card first. If the card is rejected or the portal demands an account, it falls back to a check-mailing service that pays the bill by paper check. Confirmation numbers are recorded on every payment.</p>
<p>This tool requires an AI with access to email.</p>
</div></div>""")

def users_page(base_url=""):
    users = load_json(USERS_DB, [])
    rows = ""
    for u in users:
        link = f"{base_url}/u/{u['key']}"
        has_pw = "set" if u.get("pwhash") else "not set yet"
        rows += f"""<div class=methodrow style="display:block;padding:12px 0">
<div style="display:flex;align-items:center;gap:14px"><div class=mname>{html.escape(u.get('name','')[:40])}</div>
<form method=post action=/user-delete/{u['id']}><button class=del type=submit>Remove</button></form></div>
<div class=howcopy style="font-size:13px;word-break:break-all;margin-top:4px"><a href="{link}" style="color:var(--acc);text-decoration:none">{link}</a></div>
<div class=howcopy style="font-size:12.5px;margin-top:2px">Password: {has_pw} &middot; share the link and the starting password with them. They can change it using that password.</div>
</div>"""
    if not rows:
        rows = '<p class="howcopy" style="margin-bottom:6px">No extra bill payers yet.</p>'
    return page("Bill Payers — Payer", f"""<a class=backlink href=/>&#8249; Back</a>
<div class=subwrap><h1>Bill Payers</h1>
<p class=howcopy style="margin-bottom:14px">Each bill payer gets a private link and a starting password you create. They see the same bills and payment methods, and can change their password — but only by entering the current one.</p>
{rows}
<form method=post action=/user-add style="margin-top:16px">
<input class=field style="margin-bottom:12px" type=text name=name placeholder="Name (e.g. Sam)" maxlength=30 required>
<input class=field style="margin-bottom:12px" type=password name=pw placeholder="Starting password (min 4)" minlength=4 required>
<button class=primary type=submit>Add bill payer</button>
</form></div>""")

def payer_reset_page(user, err="", done=False):
    e = f'<p class="err">{err}</p>' if err else ""
    msg = '<p class=howcopy style="text-align:center;margin-top:14px">Password updated. <a href="/u/' + user['key'] + '" style="color:var(--acc)">Sign in</a></p>' if done else ""
    return page("Change Password — Payer", f"""<div class=loginwrap>
<img class=loginlogo src=/static/logo_signin.png alt="Payer — Fast Bill Relief">
{'<h2 style="color:var(--ink);font-size:18px;margin:0 0 12px">Change your password</h2>' if not done else ''}
<form method=post action=/u/{user['key']}/reset>
<input class="field" style="margin-bottom:14px" type=password name=current placeholder="Current password" required>
<input class="field" style="margin-bottom:14px" type=password name=password placeholder="New password" minlength=4 required>
<button class="primary dark" type=submit>Save new password</button>{e}</form>{msg}
<p style="text-align:center;margin-top:16px"><a href="/u/{user['key']}" style="color:var(--mut);font-size:13.5px">Back to sign in</a></p></div>""")

def payer_login_page(user, err="", done=False):  # done handled via ?done on reset only; login page unchanged
    e = f'<p class="err">{err}</p>' if err else ""
    return page("Payer", f"""<div class=loginwrap>
<img class=loginlogo src=/static/logo_signin.png alt="Payer — Fast Bill Relief">
<form method=post action=/u/{user['key']}/login>
<input class="field" style="margin-bottom:14px" type=password name=password placeholder="Your password" autofocus>
<button class="primary dark" type=submit>Open</button>{e}</form>
<p style="text-align:center;margin-top:16px"><a href="/u/{user['key']}/reset" style="color:var(--mut);font-size:13.5px">Forgot password?</a></p></div>""")

def login_page(err=""):
    e = f'<p class="err">{err}</p>' if err else ""
    return page("Payer", f"""<div class=loginwrap>
<img class=loginlogo src=/static/logo_signin.png alt="Payer — Fast Bill Relief">
<form method=post action=/login>
<input class="field" style="margin-bottom:14px" type=password name=password placeholder="Password" autofocus>
<button class="primary dark" type=submit>Open</button>{e}</form></div>""")

SETUP_FLAG = os.path.join(DATA, ".setup_done")   # admin onboarding shown once

def bills_page(items, admin=True):
    # entry order = array order (newest first from upload). Deck: drop slide, then bills.
    all_items = [it for it in items if not it.get("hidden")]

    def short_date(s):
        # "Nov 05, 2026" -> "11.5.26"; ISO "2026-11-24" -> "11.24.26"
        m = re.match(r"([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})", s or "")
        if m:
            mon = {"Jan":1,"Feb":2,"Mar":3,"Apr":4,"May":5,"Jun":6,"Jul":7,"Aug":8,"Sep":9,"Oct":10,"Nov":11,"Dec":12}[m.group(1)]
            return f"{mon}.{int(m.group(2))}.{m.group(3)[2:]}"
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s or "")
        if m:
            return f"{int(m.group(2))}.{int(m.group(3))}.{m.group(1)[2:]}"
        return s or ""

    def slide(it, idx):
        paid = it.get("paid")
        thumb = (f'<img class=shot src=/img/{it["id"]} alt="">' if it.get("img")
                 else '<div class=shot style="display:flex;align-items:center;justify-content:center;background:var(--panel)"><span style="color:var(--faint);font-size:40px">&#128196;</span></div>')
        stamp = '<div class=stamp>Paid</div>' if paid else ""
        title = html.escape(it["name"][:34] + ("…" if len(it["name"]) > 34 else ""))
        note = (f'<div class=pnote>{html.escape(it["note"][:44] + ("…" if len(it["note"]) > 44 else ""))}</div>' if it.get("note") and it["note"] != it["name"] else "")
        action = (f'<button class=unpay formaction=/paid/{it["id"]}>Mark unpaid</button>' if paid
                  else f'<button class=paidbtn formaction=/paid/{it["id"]}>Mark paid</button>')
        return f"""<section class=slide data-idx={idx}>
<div class=billcard>{thumb}{stamp}
<div class=meta><div class=pname><a href=/img/{it["id"]}>{title}</a></div>
<div class=pdate>{html.escape(short_date(it.get("date","")))}</div></div>{note}</div>
<div class=billactions>
<form method=post action=/paid/{it["id"]}>{action}</form>
<form method=post action=/delete/{it["id"]} onsubmit="return confirm('Delete {html.escape(it["name"])}?')"><button class=del>Delete</button></form>
</div></section>"""

    slides = '<section class=slide><img class=herologo src=/static/logo_dark.png alt="Payer — Bills Made Painless"><form method=post action=/upload enctype=multipart/form-data id=bpform><div class=drop id=bpdrop><span class=droparrow>&#8679;</span><b>Drop a bill</b><span class=hint>Tap to choose an image or PDF</span><input type=file name=files id=bpfiles multiple accept=image/*,.pdf></div></form></section>'
    slides += "".join(slide(it, i+1) for i, it in enumerate(all_items))

    n = len(all_items) + 1

    menu = """<button class=hamb id=hamb aria-label="Menu"><span></span><span></span><span></span></button>
<nav class=menu id=menu><a href=/payment-methods>Payment Methods</a><a href=/users>Bill Payers</a><a href=/how-it-works>How It Works</a></nav>
<script>
const hb=document.getElementById('hamb'), mn=document.getElementById('menu');
hb.onclick=()=>mn.classList.toggle('open');
mn.onclick=e=>{{ if(e.target===mn) mn.classList.remove('open'); }};
</script>"""

    onboarding = ""
    if admin and not os.path.exists(SETUP_FLAG):
        onboarding = """
<div class=onboard>
<b>First-time setup</b>
<ul>
<li><b>Add a payment method</b> — we strongly suggest a <b>gift card</b>, not your real credit card. The AI pays with it, and a gift card caps your loss if something goes wrong.</li>
<li><b>Give the AI an email address</b> — it needs one for sign-ups and verification codes from biller sites.</li>
<li><b>Drop in your first bill</b> — snap a pic, and the AI takes it from there.</li>
</ul>
<form method=post action=/setup-done><button class=onboardbtn type=submit>Got it</button></form>
</div>"""

    return page("Payer", f"""<div class=deck id=deck>{slides}</div>{onboarding}{menu}
<script>
const d=document.getElementById('bpdrop'),fi=document.getElementById('bpfiles'),uf=d.closest('form');
const deck=document.getElementById('deck');
const slideH=()=>deck.children[0]?.offsetHeight||deck.clientHeight;
const firstSnap=()=>Math.max(0, (deck.clientHeight - slideH())/2);   // scroll pos of slide 0 centered
// wheel = flywheel: hard flicks coast with friction + detent catch per bill + tick
let vel=0, raf=null, lastT=0, lastDetent=null;
// subtle audio tick (Web Audio) — fired at each detent
let actx=null;
function tick(vol=0.028){{
  try{{
    if(!actx) actx = new (window.AudioContext||window.webkitAudioContext)();
    if(actx.state==='suspended') actx.resume();
    const t=actx.currentTime;
    const o=actx.createOscillator(), g=actx.createGain();
    o.type='square'; o.frequency.value=2200;
    g.gain.setValueAtTime(vol,t);
    g.gain.exponentialRampToValueAtTime(0.0001,t+0.03);
    o.connect(g); g.connect(actx.destination);
    o.start(t); o.stop(t+0.02);
  }}catch(e){{}}
}}
function spin(){{
  const now=performance.now();
  const dt=Math.min((now-lastT)/1000, 0.05); lastT=now;
  const h=slideH();
  // detent catch: as we near a snap line, resist motion proportionally (subtle, keeps moving)
  const rel = (deck.scrollTop % h) / h;                 // 0..1 within slide (snap lines at k*h)
  const dist = Math.min(rel, 1-rel) * h;                // px to nearest boundary
  const catchFactor = Math.max(0.85, Math.min(1, dist/14));  // whisper-subtle catch
  deck.scrollTop += vel*dt*h*catchFactor;
  vel *= Math.pow(0.14, dt);            // friction: light, long iOS-like coast
  // detent tick when a slide boundary is crossed
  const s = Math.round(deck.scrollTop/h);
  if (lastDetent===null) lastDetent=s;
  if (s !== lastDetent) {{ lastDetent=s; }}
  applyWheelFx();
  if (Math.abs(vel) > 0.04) {{
    raf=requestAnimationFrame(spin);
  }} else {{
    // settle to nearest slide (snap-relative)
    raf=null;
    // snap target: slide k centered means scrollTop = k*h (since offsetTop_k = fs + k*h, want rect top = fs)
    deck.scrollTo({{top:Math.max(0, Math.round(deck.scrollTop/h))*h, behavior:'smooth'}});
    setTimeout(applyWheelFx, 60); setTimeout(applyWheelFx, 400);
  }}
}}
// wheel/drum FX: center item full-size in front; neighbors shrink + recede behind
function applyWheelFx(){{
  const h = slideH();
  const center = deck.scrollTop + deck.clientHeight/2;  // viewport middle = the centered item
  for (const s of deck.children) {{
    const mid = s.offsetTop + s.offsetHeight/2;          // layout position — unaffected by scale transforms
    const off = Math.abs(mid - center) / (h/2);          // 0 = centered, 1 = one slide away
    const clamped = Math.min(off, 1);
    const scale = 1 - clamped*0.28;                      // neighbors 28% smaller
    const shift = clamped*22;                            // and pushed "back"
    const op = 1 - clamped*0.55;                         // and dimmed
    s.style.transform = 'translateY(0px) scale(' + scale + ')';
    s.style.opacity = op;
    s.style.zIndex = String(100 - Math.round(clamped*90));
    s.style.filter = 'brightness(' + (1 - clamped*0.45) + ')';
  }}
}}
deck.addEventListener('scroll',()=>{{ if(!raf) applyWheelFx(); }},{{passive:true}});
deck.addEventListener('scrollend',()=>applyWheelFx(),{{passive:true}});
// always open centered on the logo slide — kill browser scroll restoration
if ('scrollRestoration' in history) history.scrollRestoration='manual';
requestAnimationFrame(()=>{{
  deck.scrollTop=0;   // slide 0 already centered by deck padding
  applyWheelFx();
}});
deck.addEventListener('wheel',ev=>{{
  ev.preventDefault();
  if (ev.deltaMode === 0 && Math.abs(ev.deltaY) < 40) {{
    // small tick -> single-slide step (desktop wheel)
    if (raf) return;
    const dir=ev.deltaY>0?1:-1, h=slideH();
    deck.scrollBy({{top:dir*h, behavior:'smooth'}});
    return;
  }}
  vel = Math.max(-6, Math.min(6, vel + ev.deltaY/180));   // add impulse, capped — accumulates during coast
  if (raf) return;
  lastT=performance.now();
  raf=requestAnimationFrame(spin);
}},{{passive:false}});
// touch = full custom physics (wheel events never fire for finger swipes on iOS)
let touching=false, lastY=0, lastMoveT=0, touchVel=0;
deck.addEventListener('touchstart',ev=>{{
  if (raf) {{ cancelAnimationFrame(raf); raf=null; }}
  vel=0; touchVel=0; touching=true;
  lastY=ev.touches[0].clientY; lastMoveT=performance.now();
  lastDetent=Math.round(deck.scrollTop/slideH());
}},{{passive:true}});
deck.addEventListener('touchmove',ev=>{{
  if(!touching) return;
  ev.preventDefault();   // take over from native scroll
  const y=ev.touches[0].clientY;
  const dy=lastY-y;                       // finger up = content moves down
  lastY=y;
  const now=performance.now();
  const dt=Math.max((now-lastMoveT)/1000, 0.001); lastMoveT=now;
  const h=slideH();
  const delta = dy/h;
  deck.scrollTop += delta;
  touchVel = touchVel*0.7 + (delta/dt)*0.3;   // smoothed finger velocity (slides/sec)
}},{{passive:false}});
deck.addEventListener('touchend',ev=>{{
  if(!touching) return;
  touching=false;
  vel = Math.max(-10, Math.min(10, touchVel));   // release with the finger's momentum
  lastT=performance.now();
  raf=requestAnimationFrame(spin);             // flywheel takes over: coast + detents + tick
}},{{passive:true}});
// drop interactions
d.onclick=()=>fi.click();
async function compress(file){{
  if(!file.type.startsWith('image/') || file.type==='image/gif') return file;
  try{{
    const img = await createImageBitmap(file);
    const max = 1800;
    let {{width:w, height:h}} = img;
    if(w<=max && h<=max && file.size < 900*1024) return file;
    if(w>max || h>max){{ const s = max/Math.max(w,h); w = Math.round(w*s); h = Math.round(h*s); }}
    const cv = document.createElement('canvas'); cv.width=w; cv.height=h;
    cv.getContext('2d').drawImage(img,0,0,w,h);
    const blob = await new Promise(r=>cv.toBlob(r,'image/jpeg',0.82));
    return blob && blob.size < file.size ? new File([blob], file.name.replace(/\\.(png|webp|heic|heif)$/i,'.jpg'), {{type:'image/jpeg'}}) : file;
  }}catch(e){{ return file; }}
}}
fi.onchange=async()=>{{
  const out=[];
  for(const f of fi.files) out.push(await compress(f));
  const dt=new DataTransfer(); out.forEach(f=>dt.items.add(f));
  fi.files=dt.files; uf.submit();
}};
['dragover','dragenter'].forEach(e=>d.addEventListener(e,ev=>{{ev.preventDefault();ev.stopPropagation();d.classList.add('over');}}));
['dragleave'].forEach(e=>d.addEventListener(e,ev=>{{ev.preventDefault();d.classList.remove('over');}}));
document.addEventListener('dragover',ev=>ev.preventDefault());
document.addEventListener('drop',ev=>ev.preventDefault());
d.addEventListener('drop',ev=>{{ev.preventDefault();d.classList.remove('over');if(ev.dataTransfer.files.length){{fi.files=ev.dataTransfer.files;uf.submit();}}}});
</script>""")

# ---------------------------------------------------------------- handler
class H(BaseHTTPRequestHandler):
    server_version = "Bills/1.0"

    def log_message(self, fmt, *args):
        pass

    def _authed(self):
        c = self.headers.get("Cookie", "")
        m = re.search(COOKIE + r"=([^;]+)", c)
        if not m:
            return False
        try:
            ts, sig = m.group(1).split(".", 1)
            good = hmac.new(SECRET, ts.encode(), hashlib.sha256).hexdigest()[:32]
            return hmac.compare_digest(sig, good) and int(ts) > time.time() - 60*60*24*30
        except Exception:
            return False

    def _is_admin(self):
        # admin = session created via the master password. Payer sessions carry a marker.
        tok = self._token()
        if not tok:
            return False
        return tok not in PAYER_SESSIONS

    def _token(self):
        m = re.search(COOKIE + r"=([^;]+)", self.headers.get("Cookie", ""))
        return m.group(1) if m else None

    def _send(self, code, body, ctype="text/html; charset=utf-8", headers=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)

        m = re.match(r"^/static/([\w.-]+)$", path)
        if m and "/" not in m.group(1) and ".." not in m.group(1):
            fp = os.path.join(ROOT, "static", m.group(1))
            if os.path.exists(fp):
                ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
                return self._send(200, open(fp, "rb").read(), ctype)
            return self._send(404, "Not found")

        if not self._authed():
            # per-user payer links work without an admin session
            m = re.match(r"^/u/([A-Za-z0-9]+)$", path)
            if m:
                user = next((u for u in load_json(USERS_DB, []) if u.get("key") == m.group(1)), None)
                if user:
                    return self._send(200, payer_login_page(user, "Wrong password." if qs.get("bad") else ""))
                return self._send(404, "Not found")
            m = re.match(r"^/u/([A-Za-z0-9]+)/reset$", path)
            if m:
                user = next((u for u in load_json(USERS_DB, []) if u.get("key") == m.group(1)), None)
                if user:
                    return self._send(200, payer_reset_page(user, err="Current password is wrong." if qs.get("bad") else "", done=bool(qs.get("done"))))
                return self._send(404, "Not found")
            return self._send(200, login_page("Wrong password." if qs.get("bad") else ""))

        if path in ("/", "/bills"):
            # admin session = the master password; bill payers never see onboarding
            is_admin = self._is_admin()
            return self._send(200, bills_page(load_json(BILLPAY_DB, []), admin=is_admin))

        if path == "/payment-methods":
            return self._send(200, payment_methods_page())

        if path == "/how-it-works":
            return self._send(200, how_it_works_page())

        if path == "/users":
            host = self.headers.get("Host", "")
            proto = "https" if ".ts.net" in host or ".finite.vip" in host else "http"
            return self._send(200, users_page(f"{proto}://{host}"))

        m = re.match(r"^/pmimg/(\d+)$", path)
        if m:
            methods = load_json(PM_DB, [])
            rec = next((i for i in methods if str(i["id"]) == m.group(1)), None)
            if not rec:
                return self._send(404, "Not found")
            fp = os.path.join(BILLPAY_DIR, rec["stored"])
            if not os.path.exists(fp):
                return self._send(404, "Not found")
            ext = os.path.splitext(rec["stored"])[1].lower()
            return self._send(200, open(fp, "rb").read(), IMG_TYPES.get(ext, "application/octet-stream"))

        m = re.match(r"^/img/(\d+)$", path)
        if m:
            items = load_json(BILLPAY_DB, [])
            rec = next((i for i in items if str(i["id"]) == m.group(1)), None)
            if not rec:
                return self._send(404, "Not found")
            fp = os.path.join(BILLPAY_DIR, rec["stored"])
            if not os.path.exists(fp):
                return self._send(404, "Not found")
            ext = os.path.splitext(rec["stored"])[1].lower()
            data = open(fp, "rb").read()
            if ext == ".pdf":
                return self._send(200, data, "application/pdf",
                                  [("Content-Disposition", f'inline; filename="{quote(rec["name"])}"')])
            return self._send(200, data, IMG_TYPES.get(ext, "application/octet-stream"))

        if path == "/healthz":
            return self._send(200, "ok", "text/plain")
        return self._send(404, "Not found")

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/login":
            ln = int(self.headers.get("Content-Length", 0))
            form = self.rfile.read(ln).decode()
            pm = re.search(r'password=([^&]*)', form)
            pw = unquote_plus(pm.group(1)) if pm else ""
            if hmac.compare_digest(pw, PW):
                return self._send(303, b"", "text/plain",
                                  [("Set-Cookie", f"{COOKIE}={make_token()}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"),
                                   ("Location", "/")])
            return self._send(303, b"", "text/plain", [("Location", "/?bad=1")])

        # per-user payer login: /u/<key>/login — password checked against that user's hash
        m = re.match(r"^/u/([A-Za-z0-9]+)/login$", path)
        if m:
            ln = int(self.headers.get("Content-Length", 0))
            form = self.rfile.read(ln).decode()
            pm = re.search(r'password=([^&]*)', form)
            pw = unquote_plus(pm.group(1)) if pm else ""
            user = next((u for u in load_json(USERS_DB, []) if u.get("key") == m.group(1)), None)
            if not user:
                return self._send(404, "Not found")
            stored = user.get("pwhash", "")
            ok = bool(stored) and hmac.compare_digest(
                hashlib.sha256(("payer1:" + pw).encode()).hexdigest()[:32], stored)
            if ok:
                tok = make_token()
                PAYER_SESSIONS.add(tok)
                return self._send(303, b"", "text/plain",
                                  [("Set-Cookie", f"{COOKIE}={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"),
                                   ("Location", "/")])
            return self._send(303, b"", "text/plain", [("Location", f"/u/{user['key']}?bad=1")])

        # per-user password change: /u/<key>/reset — requires the current password
        m = re.match(r"^/u/([A-Za-z0-9]+)/reset$", path)
        if m:
            ln = int(self.headers.get("Content-Length", 0))
            form = self.rfile.read(ln).decode()
            cm = re.search(r'current=([^&]*)', form)
            pm = re.search(r'password=([^&]*)', form)
            cur = unquote_plus(cm.group(1)) if cm else ""
            pw = unquote_plus(pm.group(1)) if pm else ""
            user = next((u for u in load_json(USERS_DB, []) if u.get("key") == m.group(1)), None)
            if not user:
                return self._send(404, "Not found")
            stored = user.get("pwhash", "")
            cur_ok = bool(stored) and hmac.compare_digest(
                hashlib.sha256(("payer1:" + cur).encode()).hexdigest()[:32], stored)
            if not cur_ok:
                return self._send(303, b"", "text/plain",
                                  [("Location", f"/u/{user['key']}/reset?bad=1")])
            if len(pw) < 4:
                return self._send(303, b"", "text/plain", [("Location", f"/u/{user['key']}/reset")])
            users = load_json(USERS_DB, [])
            for u in users:
                if u.get("key") == m.group(1):
                    u["pwhash"] = hashlib.sha256(("payer1:" + pw).encode()).hexdigest()[:32]
            save_json(USERS_DB, users)
            return self._send(303, b"", "text/plain", [("Location", f"/u/{user['key']}/reset?done=1")])

        if not self._authed():
            return self._send(303, b"", "text/plain", [("Location", "/")])

        m = re.match(r"^/user-add$", path)
        if m:
            ln = int(self.headers.get("Content-Length", 0))
            form = self.rfile.read(ln).decode()
            nm = re.search(r'name=([^&]*)', form)
            pm_ = re.search(r'pw=([^&]*)', form)
            name = unquote_plus(nm.group(1)).strip()[:30] if nm else ""
            pw_new = unquote_plus(pm_.group(1)) if pm_ else ""
            if name and len(pw_new) >= 4:
                users = load_json(USERS_DB, [])
                uid = int(time.time() * 1000)
                while any(u.get("id") == uid for u in users):
                    uid += 1
                key = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")
                while any(u.get("key") == key for u in users):
                    key = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")
                # admin creates the starting password (hashed); user changes it later with that password
                users.append({"id": uid, "name": name, "key": key,
                              "pwhash": hashlib.sha256(("payer1:" + pw_new).encode()).hexdigest()[:32]})
                save_json(USERS_DB, users)
            return self._send(303, b"", "text/plain", [("Location", "/users")])

        m = re.match(r"^/user-delete/(\d+)$", path)
        if m:
            users = load_json(USERS_DB, [])
            users = [u for u in users if str(u["id"]) != m.group(1)]
            save_json(USERS_DB, users)
            return self._send(303, b"", "text/plain", [("Location", "/users")])

        if path == "/setup-done":
            open(SETUP_FLAG, "w").write("1")
            return self._send(303, b"", "text/plain", [("Location", "/")])

        m = re.match(r"^/pm-upload$", path)
        if m:
            ctype = self.headers.get("Content-Type", "")
            bm = re.search(r'boundary=([^;]+)', ctype)
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))) if bm else b""
            boundary = bm.group(1).encode() if bm else b""
            parts = body.split(b"--" + boundary) if boundary else []
            methods = load_json(PM_DB, [])
            for p in parts:
                if b"filename=" not in p or p in (b"--", b"--\r\n", b""):
                    continue
                try:
                    head, _, content = p.partition(b"\r\n\r\n")
                    content = content.rsplit(b"\r\n", 1)[0]
                    fn = re.search(rb'filename="([^"]*)"', head).group(1).decode("utf-8", "replace")
                    fn = os.path.basename(fn).strip()
                    if not fn:
                        continue
                    pid = int(time.time() * 1000)
                    while any(i.get("id") == pid for i in methods):
                        pid += 1
                    ext = os.path.splitext(fn)[1].lower() or ".bin"
                    stored = f"pm{pid}{ext}"
                    with open(os.path.join(BILLPAY_DIR, stored), "wb") as f:
                        f.write(content)
                    methods.insert(0, {"id": pid, "name": fn, "stored": stored})
                except Exception:
                    continue
            save_json(PM_DB, methods)
            return self._send(303, b"", "text/plain", [("Location", "/payment-methods")])

        m = re.match(r"^/pm-delete/(\d+)$", path)
        if m:
            methods = load_json(PM_DB, [])
            rec = next((i for i in methods if str(i["id"]) == m.group(1)), None)
            if rec:
                try:
                    os.remove(os.path.join(BILLPAY_DIR, rec["stored"]))
                except OSError:
                    pass
                methods = [i for i in methods if str(i["id"]) != m.group(1)]
                save_json(PM_DB, methods)
            return self._send(303, b"", "text/plain", [("Location", "/payment-methods")])

        m = re.match(r"^/upload$", path)
        if m:
            ctype = self.headers.get("Content-Type", "")
            bm = re.search(r'boundary=([^;]+)', ctype)
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))) if bm else b""
            note = ""
            nm = re.search(rb'name="note"\r\n\r\n([^\r]*)', body)
            if nm:
                note = nm.group(1).decode("utf-8", "replace").strip()[:120]
            boundary = bm.group(1).encode() if bm else b""
            parts = body.split(b"--" + boundary) if boundary else []
            items = load_json(BILLPAY_DB, [])
            for p in parts:
                if b"filename=" not in p or p in (b"--", b"--\r\n", b""):
                    continue
                try:
                    head, _, content = p.partition(b"\r\n\r\n")
                    content = content.rsplit(b"\r\n", 1)[0]
                    fn = re.search(rb'filename="([^"]*)"', head).group(1).decode("utf-8", "replace")
                    fn = os.path.basename(fn).strip()
                    if not fn:
                        continue
                    fid = int(time.time() * 1000)
                    while any(i.get("id") == fid for i in items):
                        fid += 1
                    ext = os.path.splitext(fn)[1].lower() or ".bin"
                    stored = f"{fid}{ext}"
                    with open(os.path.join(BILLPAY_DIR, stored), "wb") as f:
                        f.write(content)
                    items.insert(0, {"id": fid, "name": fn, "stored": stored, "img": True,
                                     "note": note, "date": time.strftime("%b %d, %Y"),
                                     "size": f"{len(content)/1024:.0f} KB" if len(content) < 1024 * 1024 else f"{len(content)/1048576:.1f} MB"})
                    if not note and content[:4] in (b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb", b"\x89PNG"):
                        lbl = auto_label(os.path.join(BILLPAY_DIR, stored))
                        if lbl:
                            items[0]["name"] = lbl
                            items[0]["note"] = lbl
                except Exception:
                    continue
            save_json(BILLPAY_DB, items)
            return self._send(303, b"", "text/plain", [("Location", "/")])

        m = re.match(r"^/paid/(\d+)$", path)
        if m:
            items = load_json(BILLPAY_DB, [])
            rec = next((i for i in items if str(i["id"]) == m.group(1)), None)
            if rec:
                if rec.get("paid"):
                    rec.pop("paid", None)
                    rec.pop("paidinfo", None)
                else:
                    rec["paid"] = True
                    rec.setdefault("paidinfo", time.strftime("%b %d, %Y"))
                save_json(BILLPAY_DB, items)
            return self._send(303, b"", "text/plain", [("Location", "/")])

        m = re.match(r"^/delete/(\d+)$", path)
        if m:
            items = load_json(BILLPAY_DB, [])
            rec = next((i for i in items if str(i["id"]) == m.group(1)), None)
            if rec:
                try:
                    os.remove(os.path.join(BILLPAY_DIR, rec["stored"]))
                except OSError:
                    pass
                items = [i for i in items if str(i["id"]) != m.group(1)]
                save_json(BILLPAY_DB, items)
            return self._send(303, b"", "text/plain", [("Location", "/")])

        return self._send(404, "Not found")

if __name__ == "__main__":
    os.makedirs(BILLPAY_DIR, exist_ok=True)
    os.makedirs(os.path.join(ROOT, "static"), exist_ok=True)
    port = int(os.environ.get("PORT", "3810"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Bills app on :{port}")
    srv.serve_forever()
