"""Accounts: a browser cookie holds the account token, Stripe decides the plan."""

import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

import requests

# Products (one product = one set of videos) per calendar month; free is a one-time allowance.
LIMITS = {"free": 1, "creator": 10, "pro": 50}
VIDEOS = {"free": 3, "creator": 10, "pro": 10}
PLAN_BY_AMOUNT = {1900: "creator", 4900: "pro"}  # Payment Link prices in cents
ENDED = {"canceled", "unpaid", "incomplete_expired"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS users (token TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,"
            " plan TEXT NOT NULL DEFAULT 'free', sub_id TEXT, month TEXT, used INTEGER NOT NULL DEFAULT 0,"
            " checked REAL NOT NULL DEFAULT 0, created REAL NOT NULL)"
        )
        # Cookieless page counter: vid is a daily salted hash, so no IP or cross-day identity is stored.
        self.db.execute("CREATE TABLE IF NOT EXISTS hits (day TEXT NOT NULL, vid TEXT NOT NULL, path TEXT, src TEXT, ev TEXT NOT NULL)")
        self.db.commit()

    def create(self, email: str) -> str | None:
        """New free account; None when the email already has one."""
        token = secrets.token_urlsafe(18)
        try:
            with self.lock, self.db:
                self.db.execute("INSERT INTO users (token, email, created) VALUES (?, ?, ?)",
                                (token, email.strip().lower(), time.time()))
        except sqlite3.IntegrityError:
            return None
        return token

    def get(self, token: str | None):
        if not token:
            return None
        return self.db.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()

    def by_email(self, email: str):
        return self.db.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()

    def remaining(self, user) -> int:
        used = user["used"] if user["plan"] == "free" or user["month"] == _month() else 0
        return max(0, LIMITS[user["plan"]] - used)

    def take(self, token: str) -> bool:
        """Reserve one product from the allowance; False when it is used up."""
        with self.lock, self.db:
            u = self.get(token)
            if not u or self.remaining(u) < 1:
                return False
            used = u["used"] if u["plan"] == "free" or u["month"] == _month() else 0
            self.db.execute("UPDATE users SET used = ?, month = ? WHERE token = ?", (used + 1, _month(), token))
        return True

    def give_back(self, token: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE users SET used = MAX(0, used - 1) WHERE token = ?", (token,))

    def set_plan(self, token: str, plan: str, sub_id: str | None) -> None:
        with self.lock, self.db:
            u = self.get(token)
            # Upgrading from free starts a fresh month count.
            reset = u is not None and u["plan"] == "free" and plan != "free"
            self.db.execute(
                "UPDATE users SET plan = ?, sub_id = ?, checked = ?" + (", used = 0, month = NULL" if reset else "")
                + " WHERE token = ?", (plan, sub_id, time.time(), token))

    def stats(self) -> dict:
        rows = self.db.execute("SELECT plan, COUNT(*) n FROM users GROUP BY plan").fetchall()
        return {r["plan"]: r["n"] for r in rows}

    def hit(self, day: str, vid: str, path: str, src: str, ev: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO hits VALUES (?, ?, ?, ?, ?)", (day, vid, path, src, ev))

    def traffic(self, days: int = 14) -> dict:
        """Per day: views, unique visitors, CTA and checkout clicks, signups; plus visitors by source."""
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
        q = lambda sql: self.db.execute(sql, (since,)).fetchall()
        per_day = {r["day"]: {"views": r["v"], "visitors": r["u"], "cta": r["c"], "checkout": r["k"], "signups": 0} for r in q(
            "SELECT day, SUM(ev='view') v, COUNT(DISTINCT CASE WHEN ev='view' THEN vid END) u, SUM(ev='cta') c,"
            " SUM(ev='checkout') k FROM hits WHERE day >= ? GROUP BY day ORDER BY day")}
        for r in q("SELECT date(created, 'unixepoch') day, COUNT(*) n FROM users WHERE date(created, 'unixepoch') >= ? GROUP BY day"):
            per_day.setdefault(r["day"], {"views": 0, "visitors": 0, "cta": 0, "checkout": 0, "signups": 0})["signups"] = r["n"]
        sources = {r["src"] or "direct": r["n"] for r in q(
            "SELECT src, COUNT(DISTINCT day || vid) n FROM hits WHERE ev='view' AND day >= ? GROUP BY src ORDER BY n DESC")}
        return {"days": dict(sorted(per_day.items())), "sources": sources}


def _month() -> str:
    return time.strftime("%Y-%m")


class Stripe:
    """The few Stripe API reads the app needs. The key is a restricted key with read access only."""

    def __init__(self, key_file: Path):
        self.key_file = key_file

    @property
    def key(self) -> str:
        if os.environ.get("STRIPE_KEY"):
            return os.environ["STRIPE_KEY"]
        return self.key_file.read_text().strip() if self.key_file.exists() else ""

    def save_key(self, key: str) -> None:
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(key.strip())
        self.key_file.chmod(0o600)

    def _get(self, path: str, params: dict | None = None) -> dict:
        r = requests.get(f"https://api.stripe.com/v1/{path}", params=params, auth=(self.key, ""), timeout=20)
        r.raise_for_status()
        return r.json()

    def paid_session(self, session_id: str | None = None, email: str | None = None) -> dict | None:
        """A completed, paid Checkout Session by id, or the newest one for an email."""
        if not self.key:
            return None
        if session_id:
            sessions = [self._get(f"checkout/sessions/{session_id}")]
        else:
            sessions = self._get("checkout/sessions", {"customer_details[email]": email, "limit": 10})["data"]
        for s in sessions:
            if s.get("status") == "complete" and s.get("payment_status") == "paid" \
                    and PLAN_BY_AMOUNT.get(s.get("amount_subtotal")):
                return s
        return None

    def subscription_ended(self, sub_id: str) -> bool:
        return self._get(f"subscriptions/{sub_id}").get("status") in ENDED


def plan_of(session: dict) -> str:
    return PLAN_BY_AMOUNT[session["amount_subtotal"]]


def refresh(store: Store, stripe: Stripe, user) -> None:
    """Drop a paid plan to free once a day if its Stripe subscription has ended."""
    if user["plan"] == "free" or not user["sub_id"] or time.time() - user["checked"] < 86400 or not stripe.key:
        return
    try:
        ended = stripe.subscription_ended(user["sub_id"])
    except requests.RequestException:
        return  # Stripe unreachable: keep the paying customer working
    store.set_plan(user["token"], "free" if ended else user["plan"], None if ended else user["sub_id"])


def check_key(key: str) -> str:
    """Why a Stripe key is unfit for the app, or "" when it fits: it must read Checkout Sessions
    and must not read the balance (a full secret key can; a restricted one without Balance access can't)."""
    if not key.startswith(("rk_", "sk_")):
        return "That is not a Stripe secret or restricted key"
    get = lambda path: requests.get(f"https://api.stripe.com/v1/{path}", auth=(key, ""), timeout=20).status_code
    try:
        if get("checkout/sessions?limit=1") != 200:
            return "The key cannot read Checkout Sessions: give it Read access to Checkout Sessions and Subscriptions"
        if get("balance") == 200:
            return "This key has full access. Create a restricted key with Read access to Checkout Sessions and Subscriptions only"
    except requests.RequestException:
        return "Could not reach Stripe to check the key, try again"
    return ""
