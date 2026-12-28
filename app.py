import json, os, random, re, threading, time, tkinter as tk, urllib.parse, urllib.request, urllib.error
from playwright.sync_api import sync_playwright

API = "https://api.pr.social/api/v1"
HOME = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "mnrtgrph")
CONF = os.path.join(HOME, "config.json")
FATAL = {"api_token_invalid", "api_key_not_active", "api_key_blocked"}
FOLLOW = re.compile(r"^(Follow|Follow Back|Suivre|S[’']abonner|Suivre en retour)$")
FOLLOWED = re.compile(r"^(Following|Requested|Suivi\(e\)|Abonné\(e\)|Demandé)")
LIKE = 'svg[height="24"][aria-label="Like"], svg[height="24"][aria-label="J’aime"]'
LIKED = 'svg[height="24"][aria-label="Unlike"], svg[height="24"][aria-label="Je n’aime plus"]'
os.makedirs(HOME, exist_ok=True)
try:
    cfg = json.load(open(CONF, encoding="utf-8"))
except (OSError, ValueError):
    cfg = {}
lock = threading.Lock()
stop, pause, manual = threading.Event(), threading.Event(), threading.Event()

def save():
    with lock:
        json.dump(cfg, open(CONF, "w", encoding="utf-8"))

def call(path, **p):
    p["api_token"] = cfg["token"]
    try:
        with urllib.request.urlopen(f"{API}/{path}?{urllib.parse.urlencode(p)}", timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            return {"error": "flood", "retry_after": int(e.headers.get("Retry-After") or 60)}
        try:
            return json.load(e)
        except ValueError:
            return {"error": f"http_{e.code}", "retry_after": 30}
    except Exception:
        return {"error": "network", "retry_after": 15}

class Worker(threading.Thread):
    def __init__(self, n, acc):
        super().__init__(daemon=True)
        self.n, self.acc, self.status, self.ok, self.ko = n, acc, "...", 0, 0
        self.logs = []
        self.choice, self.waiting = None, False

    def say(self, s):
        self.status = s
        self.logs.append(time.strftime("%H:%M:%S ") + f"N{self.n} @{self.acc} {s}")

    def sleep(self, sec):
        end = time.time() + sec
        while not stop.is_set() and (time.time() < end or pause.is_set()):
            time.sleep(0.5)
        return not stop.is_set()

    def today(self):
        return cfg.setdefault("day", {}).get(time.strftime("%F ") + self.acc, 0)

    def open_browser(self, p):
        x, y = [(0, 0), (680, 0), (0, 400), (680, 400)][self.n - 1]
        for channel in ("chrome", "msedge"):
            try:
                return p.chromium.launch_persistent_context(
                    os.path.join(HOME, "profile_" + self.acc), channel=channel, headless=False,
                    locale="fr-FR", no_viewport=True,
                    args=[f"--window-position={x},{y}", "--window-size=680,400"])
            except Exception as e:
                err = e
        raise err

    def act(self, page, order):
        page.goto(order["url"], wait_until="domcontentloaded")
        time.sleep(random.uniform(4, 7))
        follow = order.get("action", "follow") != "like"
        def done():
            if follow:
                return page.locator("header").get_by_role("button", name=FOLLOWED).count() > 0
            return page.locator(LIKED).count() > 0
        if done():
            return False
        target = (page.locator("header").get_by_role("button", name=FOLLOW) if follow
                  else page.locator(LIKE))
        target.first.click(timeout=8000)
        time.sleep(4)
        page.reload(wait_until="domcontentloaded")
        time.sleep(5)
        return done()

    def by_hand(self, page, order):
        page.goto(order["url"], wait_until="domcontentloaded")
        self.choice, self.waiting = None, True
        self.say(f"Ataovy {order['action']}, dia Vita na Ignorer")
        end = time.time() + 540  # lany daty ny tâche aorian'ny 10 min
        while not stop.is_set() and self.choice is None and time.time() < end:
            time.sleep(0.5)
        self.waiting = False
        return self.choice == "ok"

    def run(self):
        try:
            with sync_playwright() as p:
                ctx = self.open_browser(p)
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto("https://www.instagram.com/")
                self.loop(ctx, page)
                ctx.close()
        except Exception as e:
            self.say(f"Erreur : {str(e)[:90]}")

    def loop(self, ctx, page):
        session = 0
        while not stop.is_set():
            if not any(c["name"] == "sessionid" for c in ctx.cookies()):
                self.say("Connectez-vous à Instagram")
                self.sleep(5)
                continue
            if "/challenge" in page.url or "/suspended" in page.url:
                return self.say("Arrêt : Instagram demande une vérification")
            if page.locator(f'a[href="/{self.acc}/"]').count() == 0:
                self.say("En attente : le compte connecté doit être @" + self.acc)
                if self.sleep(8):
                    page.goto("https://www.instagram.com/")
                    self.sleep(5)
                continue
            if self.today() >= cfg["daily"]:
                return self.say("Objectif du jour atteint")
            order = None
            for sid in (1, 2):
                r = call("getOrder", service_id=sid, account_identity=self.acc)
                if "response" in r:
                    order = r["response"]
                    order.setdefault("action", "follow" if sid == 1 else "like")
                    break
                err = r.get("error", "empty")
                if err in FATAL:
                    stop.set()
                if err != "empty":
                    break
            if not order:
                self.say(f"Pas de tâche ({err})")
                self.sleep(int(r.get("retry_after", 60)))
                continue
            self.say(f"{order['action']} en cours")
            start = time.time()
            try:
                good = not stop.is_set() and self.by_hand(page, order)
            except Exception:
                good = False
            if good:
                self.sleep(max(0, int(order.get("retry_after", 15)) - (time.time() - start)))
                r = call("check", order_id=order["id"], account_identity=self.acc)
                good = "error" not in r
            if good:
                self.ok += 1
                session += 1
                cfg["day"][time.strftime("%F ") + self.acc] = self.today() + 1
                save()
                self.say("✔ tâche validée")
            else:
                self.ko += 1
                call("ignore", order_id=order["id"], account_identity=self.acc)
                self.say("✖ tâche ignorée")
            if session >= cfg["session"]:
                session = 0
                self.say(f"Pause {cfg['rest']} min")
                self.sleep(cfg["rest"] * 60)
            else:
                self.sleep(random.uniform(30, 70))

root = tk.Tk()
root.title("mnrt.grph PC v3 (tanana)")
root.configure(bg="#0b1530")
style = dict(bg="#0b1530", fg="white")
workers, fields, rows = [], [], []

def entry(label, value, row, **kw):
    tk.Label(root, text=label, **style).grid(row=row, column=0, sticky="w", padx=8, pady=2)
    e = tk.Entry(root, width=40, **kw)
    e.insert(0, value)
    e.grid(row=row, column=1, columnspan=3, sticky="we", padx=8)
    return e

token = entry("Jeton pr.social", cfg.get("token", ""), 0, show="•")
accs = (cfg.get("accounts", []) + [""] * 4)[:4]
fields = [entry(f"Compte navigateur {i + 1}", accs[i], i + 1) for i in range(4)]

def choose(n, value):
    for w in workers:
        if w.n == n and w.waiting:
            w.choice = value

for i, f in enumerate(fields):
    f.config(width=24)
    f.grid(columnspan=1)
    for col, text, color, value in ((2, "✓ Vita", "#2ecc71", "ok"), (3, "✕ Ignorer", "#e74c3c", "no")):
        tk.Button(root, text=text, bg=color, fg="white",
                  command=lambda n=i + 1, v=value: choose(n, v)).grid(row=i + 1, column=col, padx=4)
session = entry("Tâches avant pause", cfg.get("session", 10), 5)
rest = entry("Pause (minutes)", cfg.get("rest", 30), 6)
daily = entry("Objectif par jour", cfg.get("daily", 50), 7)

def start():
    if any(w.is_alive() for w in workers):
        return
    names = [f.get().strip().lstrip("@").lower() for f in fields]
    try:
        cfg.update(token=token.get().strip(), accounts=names, session=max(1, int(session.get())),
                   rest=max(1, int(rest.get())), daily=max(1, int(daily.get())))
    except ValueError:
        info.config(text="Les trois derniers champs sont des nombres")
        return
    used = [n for n in names if n]
    if not cfg["token"] or not used or len(set(used)) != len(used):
        info.config(text="Jeton et comptes différents obligatoires")
        return
    save()
    stop.clear()
    pause.clear()
    workers[:] = [Worker(i + 1, n) for i, n in enumerate(names) if n]
    for w in workers:
        w.start()

def toggle():
    pause.clear() if pause.is_set() else pause.set()

bar = tk.Frame(root, bg="#0b1530")
bar.grid(row=8, column=0, columnspan=4, pady=6)
for text, color, cmd in (("▶ Démarrer", "#2ecc71", start), ("⏸ Pause / Reprendre", "#1e6bff", toggle),
                         ("■ Arrêter", "#e74c3c", stop.set)):
    tk.Button(bar, text=text, bg=color, fg="white", command=cmd, width=18).pack(side="left", padx=4)
info = tk.Label(root, **style)
info.grid(row=9, column=0, columnspan=4)
journal = tk.Text(root, height=14, width=80, bg="#111d3d", fg="#cbd5e1")
journal.grid(row=10, column=0, columnspan=4, padx=8, pady=8)

def refresh():
    info.config(text="\n".join(f"N{w.n} @{w.acc} : {w.status}  ✔{w.ok} ✖{w.ko} auj.{w.today()}" for w in workers)
                or info.cget("text"))
    for w in workers:
        while w.logs:
            journal.insert("end", w.logs.pop(0) + "\n")
            journal.see("end")
    root.after(1000, refresh)

refresh()
root.mainloop()
