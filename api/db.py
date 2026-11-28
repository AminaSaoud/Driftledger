"""Base du portail (SQLite, module standard sqlite3 : aucune dépendance).

Contient ce que les CSV et la blockchain ne contiennent pas : les actions
humaines.
- alert_state : cycle de vie d'une alerte (prise en compte, qualification de
  la cause, résolution manuelle) ;
- alert_comment : commentaires sur une alerte ;
- audit_log : journal de TOUTES les actions humaines (auteur, date, motif).

Les alertes elles-mêmes ne sont pas stockées : elles sont recalculées depuis
les CSV du run (api/alerts.py) et identifiées par « run:org:round_debut ».
"""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_state (
    alert_id      TEXT PRIMARY KEY,
    run           TEXT NOT NULL,
    org           INTEGER NOT NULL,
    acknowledged_at REAL, acknowledged_by TEXT,
    cause         TEXT, cause_note TEXT, qualified_at REAL, qualified_by TEXT,
    resolved_at   REAL, resolved_by TEXT, resolution_note TEXT
);
CREATE TABLE IF NOT EXISTS alert_comment (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id  TEXT NOT NULL,
    ts        REAL NOT NULL,
    author    TEXT NOT NULL,
    text      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        REAL NOT NULL,
    actor     TEXT NOT NULL,
    role      TEXT NOT NULL,
    org       INTEGER,
    action    TEXT NOT NULL,
    target    TEXT,
    details   TEXT,
    reason    TEXT
);
CREATE TABLE IF NOT EXISTS org_deployment (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run       TEXT NOT NULL,
    org       INTEGER NOT NULL,
    round     INTEGER NOT NULL,
    model_hash TEXT,
    verified  INTEGER,             -- 1 intègre, 0 falsifié, NULL non vérifiable
    ts        REAL NOT NULL,
    actor     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS org_status (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    org       INTEGER NOT NULL,
    status    TEXT NOT NULL,        -- active | suspended | revoked
    reason    TEXT,
    ts        REAL NOT NULL,
    actor     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_release (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run       TEXT NOT NULL,
    round     INTEGER NOT NULL,
    action    TEXT NOT NULL,        -- publish | withdraw | annotate
    note      TEXT,
    ts        REAL NOT NULL,
    actor     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comment_alert ON alert_comment(alert_id);
CREATE INDEX IF NOT EXISTS idx_deploy ON org_deployment(run, org);
CREATE INDEX IF NOT EXISTS idx_audit_target ON audit_log(target);
"""


class PortalDB:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        with self._lock:
            conn = sqlite3.connect(self.path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    # ---------- alertes ----------
    def alert_states(self, run: str) -> dict:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM alert_state WHERE run = ?", (run,)).fetchall()
        return {r["alert_id"]: dict(r) for r in rows}

    def update_alert(self, alert_id: str, run: str, org: int, **fields) -> None:
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        updates = ", ".join(f"{k} = excluded.{k}" for k in fields)
        with self._conn() as c:
            c.execute(
                f"INSERT INTO alert_state (alert_id, run, org, {cols}) VALUES (?, ?, ?, {marks}) "
                f"ON CONFLICT(alert_id) DO UPDATE SET {updates}",
                (alert_id, run, org, *fields.values()),
            )

    def add_comment(self, alert_id: str, author: str, text: str) -> dict:
        ts = time.time()
        with self._conn() as c:
            cur = c.execute("INSERT INTO alert_comment (alert_id, ts, author, text) VALUES (?, ?, ?, ?)",
                            (alert_id, ts, author, text))
        return {"id": cur.lastrowid, "alert_id": alert_id, "ts": ts, "author": author, "text": text}

    def comments(self, alert_id: str) -> list:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM alert_comment WHERE alert_id = ? ORDER BY ts", (alert_id,))
            return [dict(r) for r in rows.fetchall()]

    def comment_counts(self, run: str) -> dict:
        with self._conn() as c:
            rows = c.execute(
                "SELECT alert_id, COUNT(*) AS n FROM alert_comment WHERE alert_id LIKE ? GROUP BY alert_id",
                (f"{run}:%",)).fetchall()
        return {r["alert_id"]: r["n"] for r in rows}

    # ---------- version déployée par organisation ----------
    def deploy(self, run: str, org: int, rnd: int, model_hash: str | None,
               verified: bool | None, actor: str) -> dict:
        ts = time.time()
        v = None if verified is None else int(verified)
        with self._conn() as c:
            c.execute("INSERT INTO org_deployment (run, org, round, model_hash, verified, ts, actor) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (run, org, rnd, model_hash, v, ts, actor))
        return {"run": run, "org": org, "round": rnd, "model_hash": model_hash,
                "verified": verified, "ts": ts, "actor": actor}

    def deployments(self, run: str, org: int) -> list:
        """Historique des déploiements, le plus récent d'abord."""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM org_deployment WHERE run = ? AND org = ? ORDER BY id DESC",
                             (run, org)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["verified"] = None if d["verified"] is None else bool(d["verified"])
            out.append(d)
        return out

    # ---------- statut des organisations (global au consortium) ----------
    def set_org_status(self, org: int, status: str, reason: str | None, actor: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO org_status (org, status, reason, ts, actor) VALUES (?, ?, ?, ?, ?)",
                      (org, status, reason, time.time(), actor))

    def org_statuses(self) -> dict:
        """{org: dernière ligne de statut} ; absente = active."""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM org_status ORDER BY id").fetchall()
        out = {}
        for r in rows:
            out[r["org"]] = dict(r)
        return out

    # ---------- publication des versions du modèle global ----------
    def release_action(self, run: str, rnd: int, action: str, note: str | None, actor: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO model_release (run, round, action, note, ts, actor) VALUES (?, ?, ?, ?, ?, ?)",
                      (run, rnd, action, note, time.time(), actor))

    def releases(self, run: str) -> dict:
        """{round: {"status": published|withdrawn|None, "notes": [...], ...}}."""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM model_release WHERE run = ? ORDER BY id", (run,)).fetchall()
        out = {}
        for r in rows:
            e = out.setdefault(r["round"], {"status": None, "notes": [], "published_at": None,
                                            "withdrawn_at": None, "withdraw_reason": None})
            if r["action"] == "publish":
                e.update(status="published", published_at=r["ts"], withdrawn_at=None, withdraw_reason=None)
                if r["note"]:
                    e["notes"].append({"ts": r["ts"], "actor": r["actor"], "text": r["note"]})
            elif r["action"] == "withdraw":
                e.update(status="withdrawn", withdrawn_at=r["ts"], withdraw_reason=r["note"])
            elif r["action"] == "annotate" and r["note"]:
                e["notes"].append({"ts": r["ts"], "actor": r["actor"], "text": r["note"]})
        return out

    # ---------- journal d'audit ----------
    def log(self, user: dict, action: str, target: str | None = None,
            details: dict | None = None, reason: str | None = None) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO audit_log (ts, actor, role, org, action, target, details, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), user["sub"], user["role"], user.get("org"), action, target,
                 json.dumps(details, ensure_ascii=False) if details else None, reason),
            )

    def audit(self, target_prefix: str | None = None, limit: int = 500) -> list:
        q, args = "SELECT * FROM audit_log", []
        if target_prefix:
            q += " WHERE target LIKE ?"
            args.append(f"{target_prefix}%")
        q += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        with self._conn() as c:
            rows = c.execute(q, args).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["details"] = json.loads(d["details"]) if d["details"] else None
            out.append(d)
        return out
