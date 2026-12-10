"""Support chat of the online editor (edit.py): one conversation per account, like a chat channel.

- A customer clicks «Hilfe» in the editor (web/hilfe.js) and writes. The portrait that is open goes with the message.
- The admin gets an email and answers on web/support.html, next to the customer's portraits.
- The customer sees the answer in the editor (a number on the «Hilfe» button) and gets an email.
- No other service: all messages are in one file under --data.

File:
  .support.json   {uid: {"msgs": [{"id", "t", "by": "user"|"admin", "text", "head"}],
                         "seen_user", "seen_admin", "mail_user", "mail_admin"}}
  seen_* = time when that side last read the conversation, mail_* = time of the last email to that side.
"""
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from lookingportrait.accounts import lang_of

MAX_TEXT = 4000
MAX_MSGS = 1000  # per conversation: older ones are dropped
MAIL_GAP = 600  # s: not one email per line when somebody writes many short messages
HEAD = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
SIDES = ("user", "admin")


class Support:
    def __init__(self, data: Path, accounts):
        self.path = data / ".support.json"
        self.accounts = accounts
        self.lock = threading.RLock()
        try:
            self.db = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.db = {}

    # ---- storage
    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.db, ensure_ascii=False))
        os.replace(tmp, self.path)

    def _thread(self, uid: str) -> dict:
        return self.db.setdefault(uid, {"msgs": [], "seen_user": 0, "seen_admin": 0, "mail_user": 0, "mail_admin": 0})

    # ---- reading
    def messages(self, uid: str) -> list[dict]:
        return list((self.db.get(uid) or {}).get("msgs", []))

    def unread(self, uid: str, side: str) -> int:
        """How many messages of the other side this side has not read."""
        th = self.db.get(uid)
        if not th:
            return 0
        return sum(1 for m in th["msgs"] if m["by"] != side and m["t"] > th["seen_" + side])

    def seen(self, uid: str, side: str):
        with self.lock:
            th = self.db.get(uid)
            if th and self.unread(uid, side):
                th["seen_" + side] = time.time()
                self._save()

    def overview(self) -> list[dict]:
        """For the admin: every conversation, the newest first."""
        out = []
        for uid, th in self.db.items():
            if not th["msgs"]:
                continue
            u = self.accounts.user(uid) or {}
            last = th["msgs"][-1]
            out.append({"id": uid, "name": u.get("name") or "", "email": u.get("email") or "", "gone": not u,
                        "count": len(th["msgs"]), "unread": self.unread(uid, "admin"),
                        "last": {"t": last["t"], "by": last["by"], "text": last["text"][:140]}})
        return sorted(out, key=lambda o: -o["last"]["t"])

    def unread_admin(self) -> int:
        return sum(self.unread(uid, "admin") for uid in self.db)

    # ---- writing
    def post(self, uid: str, by: str, text: str, head: str | None = None, base_url: str = "") -> dict:
        """Adds a message and tells the other side by email. ValueError = the text is empty."""
        text = re.sub(r"\n{3,}", "\n\n", str(text or "").replace("\r\n", "\n").strip())[:MAX_TEXT]
        if not text:
            raise ValueError("Bitte zuerst etwas schreiben.")
        if by not in SIDES:
            raise ValueError("by")
        now = time.time()
        with self.lock:
            th = self._thread(uid)
            m = {"id": secrets.token_hex(6), "t": now, "by": by, "text": text}
            if head and HEAD.match(head):
                m["head"] = head
            th["msgs"].append(m)
            del th["msgs"][:-MAX_MSGS]
            th["seen_" + by] = now  # who writes has read
            other = "admin" if by == "user" else "user"
            # one email per «burst»: again after a pause, or when the other side has read in between
            mail = now - th["mail_" + other] > MAIL_GAP or th["seen_" + other] > th["mail_" + other]
            if mail:
                th["mail_" + other] = now
            self._save()
        if mail and base_url:
            self._notify(uid, m, base_url)
        return m

    def drop(self, uid: str):
        """The account is deleted: its conversation goes too."""
        with self.lock:
            if self.db.pop(uid, None) is not None:
                self._save()

    # ---- email
    def _notify(self, uid: str, m: dict, base_url: str):
        mail = self.accounts.mail
        u = self.accounts.user(uid)
        if not mail.on or not u:
            return
        who = u["name"] or u["email"]
        if m["by"] == "user":
            to = os.environ.get("SUPPORT_MAIL") or mail.sender
            args = (to, f"Support: Nachricht von {who}",
                    f"{who} ({u['email']}) schreibt im Support-Chat:\n\n{m['text']}\n\n"
                    + (f"Es geht um das Portrait «{m['head']}».\n\n" if m.get("head") else "")
                    + f"{base_url}/web/support.html?u={uid}\n\n"
                    f"Antworte am besten auf der Support-Seite. Dann sieht {who} die Antwort auch im Editor.\n\nLooking Portrait\n")
            kw = {"button": "Im Support antworten", "reply_to": u["email"]}
        else:
            if not u["active"] or not u["email"]:
                return
            hello, link = (" " + u["name"]) if u["name"] else "", f"{base_url}/web/einfach.html?hilfe=1"
            if lang_of(u.get("lang")) == "en":  # the language of the account, as for «Your portrait is ready»
                args = (u["email"], "Answer from Looking Portrait support",
                        f"Hello{hello}\n\nWe answered you in the editor:\n\n{m['text']}\n\n{link}\n\n"
                        f"You can also write back there: click «Help» at the bottom right.\n\nLooking Portrait\n")
                kw = {"button": "View answer", "lang": "en"}
            else:
                args = (u["email"], "Antwort vom Looking Portrait Support",
                        f"Hallo{hello}\n\nWir haben dir im Editor geantwortet:\n\n{m['text']}\n\n{link}\n\n"
                        f"Dort kannst du auch zurückschreiben: Klick unten rechts auf «Hilfe».\n\nLooking Portrait\n")
                kw = {"button": "Antwort ansehen"}

        def send():
            try:
                mail.send(*args, **kw)
            except Exception as e:  # noqa: BLE001
                print("Mail-Fehler (Support):", e, flush=True)

        if mail.host == "test":
            send()
        else:  # the SMTP server can take seconds: the chat must not wait for it
            threading.Thread(target=send, daemon=True).start()
