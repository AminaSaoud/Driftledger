"""API du portail DriftLedger.

Lancement (depuis la racine du dépôt) :
    .venv/Scripts/python.exe -m uvicorn api.main:app --port 8001

Toutes les routes sont sous /api. Le portail React (web/) s'y connecte via le
proxy de Vite en développement.

Règle de confidentialité : le filtrage par rôle est fait ICI, côté serveur.
Une organisation ne reçoit jamais les données d'une autre organisation.
"""
import asyncio
import time
import json
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from api.alerts import CAUSES, build_alerts
from api.data import RunNotFound, RunStore
from api.chain import (
    ChainUnavailable, VerifierPool, ipfs_status, ledger_csv, node_status, overhead_stats,
)
from api.control import (
    SCENARIOS, NotControllable, SimulationManager, control_path, is_finished, read_control,
    update_control,
)
from api.db import PortalDB
from api.security import (
    AuthError, ChallengeStore, make_token, read_token, recover_address, resolve_role,
)
from api.settings import Settings, get_settings
from src.fl.drift_policy import POLICIES, DriftPolicy


def create_app(settings: Settings | None = None, verifier_factory=None,
               simulation_manager=None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="DriftLedger API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"],
    )
    challenges = ChallengeStore(settings.challenge_ttl_s)
    store = RunStore(settings.runs_dir, settings.live_window_s)
    db = PortalDB(settings.db_path)
    verifiers = VerifierPool(settings.contract_info, settings.ipfs_api, factory=verifier_factory)
    sims = simulation_manager or SimulationManager(settings.control_dir, settings.sim_log_dir)

    def org_status_of(org) -> str:
        row = db.org_statuses().get(org)
        return row["status"] if row else "active"

    def roles() -> dict:
        if not settings.roles_file.exists():
            raise HTTPException(503, f"{settings.roles_file} introuvable : lancez "
                                     "python blockchain/besu/setup_network.py")
        return json.loads(Path(settings.roles_file).read_text(encoding="utf-8"))

    # ---------------- dépendances d'accès ----------------

    def session(authorization: str = Header(default="")) -> dict:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "Connexion requise")
        try:
            claims = read_token(authorization.removeprefix("Bearer "), settings.secret)
        except AuthError as e:
            raise HTTPException(401, str(e))
        if claims.get("role") == "organisation" and org_status_of(claims.get("org")) == "revoked":
            raise HTTPException(401, "Organisation révoquée par le coordinateur")
        return claims

    def require(*allowed):
        def dep(user: dict = Depends(session)) -> dict:
            if user["role"] not in allowed:
                raise HTTPException(403, "Accès réservé à : " + ", ".join(allowed))
            return user
        return dep

    def get_run(run: str | None):
        try:
            return store.get(run)
        except RunNotFound as e:
            raise HTTPException(404, str(e))

    # ---------------- authentification ----------------

    class VerifyBody(BaseModel):
        address: str
        signature: str

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/auth/challenge")
    def challenge(address: str):
        try:
            return challenges.issue(address, settings.domain, settings.chain_id)
        except AuthError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/auth/verify")
    def verify(body: VerifyBody):
        try:
            message = challenges.consume(body.address)
            signer = recover_address(message, body.signature)
            if signer.lower() != body.address.lower():
                raise AuthError("La signature ne correspond pas à cette adresse")
            role = resolve_role(signer, roles())
            if role["role"] == "organisation" and org_status_of(role["org"]) == "revoked":
                raise AuthError("Organisation révoquée par le coordinateur")
        except AuthError as e:
            raise HTTPException(401, str(e))
        claims = {"sub": signer, **role}
        token = make_token(claims, settings.secret, settings.token_ttl_min)
        return {"token": token, "address": signer, **role}

    @app.get("/api/auth/me")
    def me(user: dict = Depends(session)):
        return {"address": user["sub"], "role": user["role"], "org": user.get("org"),
                "expires_at": user["exp"]}

    # ---------------- commun à tous les rôles ----------------

    @app.get("/api/runs")
    def runs(user: dict = Depends(session)):
        return store.list()

    @app.get("/api/global/metrics")
    def global_metrics(run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        return {"run": r.summary(), "rounds": r.global_metrics()}

    @app.get("/api/models")
    def models(run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        rel = db.releases(r.name)
        versions = [{**v, "release": rel.get(v["round"], {"status": None, "notes": []})}
                    for v in r.models()]
        return {"run": r.summary(), "versions": versions}

    # ---------------- organisation : SES données seulement ----------------

    @app.get("/api/org/status")
    def org_status(run: str | None = None, user: dict = Depends(require("organisation"))):
        return get_run(run).org_status(user["org"])

    @app.get("/api/org/metrics")
    def org_metrics(run: str | None = None, user: dict = Depends(require("organisation"))):
        r = get_run(run)
        return {"run": r.summary(), "org": user["org"], "rounds": r.org_metrics(user["org"]),
                "global": r.global_metrics()}

    # ---------------- coordinateur ----------------

    @app.get("/api/coord/overview")
    def coord_overview(run: str | None = None, user: dict = Depends(require("coordinator"))):
        return get_run(run).overview()

    @app.get("/api/coord/organisations/{cid}/metrics")
    def coord_org_metrics(cid: int, run: str | None = None,
                          user: dict = Depends(require("coordinator"))):
        r = get_run(run)
        return {"run": r.summary(), "org": cid, "rounds": r.org_metrics(cid)}

    # ---------------- alertes (phase 2) ----------------

    def org_alerts(r, org: int) -> list:
        return build_alerts(r.name, org, r.org_metrics(org), db.alert_states(r.name),
                            db.comment_counts(r.name), settings.alert_severity)

    def my_alert(run: str | None, alert_id: str, user: dict):
        """Alerte de l'organisation connectée, sinon 404 (jamais celle d'une autre)."""
        r = get_run(run)
        for a in org_alerts(r, user["org"]):
            if a["id"] == alert_id:
                return r, a
        raise HTTPException(404, "Alerte introuvable pour votre organisation")

    class QualifyBody(BaseModel):
        cause: str
        note: str | None = None

    class TextBody(BaseModel):
        text: str

    class NoteBody(BaseModel):
        note: str | None = None

    @app.get("/api/alerts/causes")
    def alert_causes(user: dict = Depends(session)):
        return [{"value": k, "label": v} for k, v in CAUSES.items()]

    @app.get("/api/org/alerts")
    def list_org_alerts(run: str | None = None, user: dict = Depends(require("organisation"))):
        r = get_run(run)
        return {"run": r.summary(), "alerts": org_alerts(r, user["org"])}

    @app.get("/api/org/alerts/{alert_id}")
    def org_alert_detail(alert_id: str, run: str | None = None,
                         user: dict = Depends(require("organisation"))):
        r, a = my_alert(run, alert_id, user)
        rows = r.org_metrics(user["org"])
        lo = a["start_round"] - 5
        hi = (a["end_round"] or a["last_round"]) + 2
        return {
            "run": r.summary(),
            "alert": a,
            "rounds": [x for x in rows if lo <= x["round"] <= hi],
            "comments": db.comments(alert_id),
            "history": db.audit(target_prefix=alert_id),
        }

    @app.post("/api/org/alerts/{alert_id}/acknowledge")
    def acknowledge(alert_id: str, run: str | None = None,
                    user: dict = Depends(require("organisation"))):
        r, a = my_alert(run, alert_id, user)
        if not a["acknowledged_at"]:
            db.update_alert(alert_id, r.name, user["org"],
                            acknowledged_at=time.time(), acknowledged_by=user["sub"])
            db.log(user, "alerte.prise_en_compte", alert_id)
        return my_alert(run, alert_id, user)[1]

    @app.post("/api/org/alerts/{alert_id}/qualify")
    def qualify(alert_id: str, body: QualifyBody, run: str | None = None,
                user: dict = Depends(require("organisation"))):
        if body.cause not in CAUSES:
            raise HTTPException(422, f"Cause inconnue : {body.cause}")
        r, a = my_alert(run, alert_id, user)
        now = time.time()
        fields = {"cause": body.cause, "cause_note": (body.note or "").strip() or None,
                  "qualified_at": now, "qualified_by": user["sub"]}
        if not a["acknowledged_at"]:          # qualifier vaut prise en compte
            fields.update(acknowledged_at=now, acknowledged_by=user["sub"])
        db.update_alert(alert_id, r.name, user["org"], **fields)
        db.log(user, "alerte.qualification", alert_id,
               details={"cause": body.cause, "ancienne_cause": a["cause"]}, reason=fields["cause_note"])
        return my_alert(run, alert_id, user)[1]

    @app.post("/api/org/alerts/{alert_id}/comments")
    def comment(alert_id: str, body: TextBody, run: str | None = None,
                user: dict = Depends(require("organisation"))):
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "Commentaire vide")
        if len(text) > 2000:
            raise HTTPException(422, "Commentaire trop long (2000 caractères maximum)")
        my_alert(run, alert_id, user)
        c = db.add_comment(alert_id, user["sub"], text)
        db.log(user, "alerte.commentaire", alert_id, details={"comment_id": c["id"]})
        return c

    @app.post("/api/org/alerts/{alert_id}/resolve")
    def resolve(alert_id: str, body: NoteBody, run: str | None = None,
                user: dict = Depends(require("organisation"))):
        r, a = my_alert(run, alert_id, user)
        if a["status"] == "resolue":
            raise HTTPException(409, "Alerte déjà résolue")
        note = (body.note or "").strip() or None
        db.update_alert(alert_id, r.name, user["org"], resolved_at=time.time(),
                        resolved_by=user["sub"], resolution_note=note)
        db.log(user, "alerte.resolution_manuelle", alert_id, reason=note)
        return my_alert(run, alert_id, user)[1]

    # ---------------- participation (phase 2) ----------------

    @app.get("/api/org/contributions")
    def contributions(run: str | None = None, user: dict = Depends(require("organisation"))):
        r = get_run(run)
        return {"run": r.summary(), "org": user["org"], "rounds": r.contributions(user["org"]),
                "ipfs_gateway": settings.ipfs_gateway}

    # ---------------- coordinateur : alertes et journal ----------------

    @app.get("/api/coord/alerts")
    def coord_alerts(run: str | None = None, user: dict = Depends(require("coordinator"))):
        r = get_run(run)
        orgs = sorted({int(c) for c in r.clients()["client"].unique()}) if not r.clients().empty else []
        alerts = [a for o in orgs for a in org_alerts(r, o)]
        return {"run": r.summary(),
                "alerts": sorted(alerts, key=lambda a: (a["start_round"], a["org"]), reverse=True)}

    @app.get("/api/coord/audit")
    def coord_audit(run: str | None = None, user: dict = Depends(require("coordinator"))):
        r = get_run(run)
        return {"run": r.summary(), "entries": db.audit(target_prefix=f"{r.name}:")}

    # ---------------- registre, traçabilité, vérification (phase 3) ----------------

    def verifier(r):
        try:
            return verifiers.get(r)
        except ChainUnavailable as e:
            raise HTTPException(503, str(e))
        except Exception as e:                     # nœud tombé entre deux requêtes
            verifiers.forget(r.name)
            raise HTTPException(503, f"Blockchain injoignable : {type(e).__name__}")

    def ledger_of(r) -> dict:
        try:
            verifier(r)
            return verifiers.ledger(r)
        except HTTPException:
            raise
        except Exception as e:
            verifiers.forget(r.name)
            raise HTTPException(503, f"Lecture du registre impossible : {type(e).__name__}")

    def run_verification(fn):
        try:
            return fn()
        except KeyError as e:
            raise HTTPException(404, str(e).strip("'\""))
        except FileNotFoundError as e:
            raise HTTPException(404, str(e))
        except ChainUnavailable as e:
            raise HTTPException(503, str(e))

    def check_org_scope(user: dict, org: int | None):
        """Une organisation ne vérifie que le modèle global ou SES modèles locaux."""
        if user["role"] == "organisation" and org is not None and org != user["org"]:
            raise HTTPException(403, "Vous ne pouvez vérifier que les modèles de votre organisation")

    class ModelCheck(BaseModel):
        round: int
        org: int | None = None
        source: str = "local"

    @app.get("/api/chain/status")
    def chain_status(run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        info = r.chain_info()
        if not info.get("enabled"):
            return {"available": False, "recorded": False,
                    "reason": "Ce run n'a pas été enregistré sur la blockchain."}
        try:
            v = verifiers.get(r)
            return {"available": True, "recorded": True, "contract": info["address"],
                    "chain_id": v.w3.eth.chain_id, "block": v.w3.eth.block_number,
                    "last_committed_round": v.f.lastCommittedRound().call(),
                    "mode": info.get("mode"), "ipfs": bool(info.get("ipfs", {}).get("enabled"))}
        except Exception as e:
            verifiers.forget(r.name)
            reason = str(e) if isinstance(e, ChainUnavailable) else f"Blockchain injoignable ({type(e).__name__})"
            return {"available": False, "recorded": True, "contract": info.get("address"), "reason": reason}

    @app.get("/api/ledger")
    def ledger(run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        return {"run": r.summary(), **ledger_of(r)}

    @app.get("/api/trace")
    def trace(round: int, run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        led = ledger_of(r)
        commit = next((x for x in led["rounds"] if x["round"] == round), None)
        if commit is None:
            raise HTTPException(404, f"Round {round} absent du registre")
        prev = next((x for x in led["rounds"] if x["round"] == round - 1), None)
        return {"run": r.summary(), "round": round, "commit": commit,
                "received_model_hash": prev["global_model_hash"] if prev else None,
                "clients": [u for u in led["updates"] if u["round"] == round]}

    @app.post("/api/verify")
    def verify_model(body: ModelCheck, run: str | None = None, user: dict = Depends(session)):
        if body.source not in ("local", "ipfs"):
            raise HTTPException(422, "source : local ou ipfs")
        check_org_scope(user, body.org)
        r = get_run(run)
        v = verifier(r)
        res = run_verification(lambda: v.verify_global(body.round, body.source) if body.org is None
                               else v.verify_local(body.round, body.org, body.source))
        db.log(user, "verification.modele", f"{r.name}:{body.org if body.org is not None else 'global'}:{body.round}",
               details={"source": body.source, "verdict": res["verdict"]})
        return res

    @app.post("/api/verify/tamper")
    def verify_tamper(body: ModelCheck, run: str | None = None, user: dict = Depends(session)):
        check_org_scope(user, body.org)
        r = get_run(run)
        v = verifier(r)
        return run_verification(lambda: v.tamper_demo(body.round, body.org))

    @app.post("/api/verify/all")
    def verify_everything(run: str | None = None, source: str = "local",
                          user: dict = Depends(require("auditor", "coordinator"))):
        if source not in ("local", "ipfs"):
            raise HTTPException(422, "source : local ou ipfs")
        r = get_run(run)
        v = verifier(r)
        res = run_verification(lambda: v.verify_all(source))
        db.log(user, "verification.complete", f"{r.name}:tout",
               details={k: res[k] for k in ("source", "global_ok", "global_total", "local_ok",
                                            "local_total", "signatures_ok", "signatures_total")})
        return res

    @app.get("/api/models/{round}/file")
    def model_file(round: int, run: str | None = None, user: dict = Depends(session)):
        r = get_run(run)
        path = r.path / "models" / f"round_{round:03d}_global.npz"
        if not path.exists():
            raise HTTPException(404, f"Modèle global du round {round} introuvable")
        return FileResponse(path, media_type="application/octet-stream",
                            filename=f"{r.name}_round_{round:03d}_global.npz")

    # ---------------- version déployée chez l'organisation ----------------

    class DeployBody(BaseModel):
        round: int

    @app.get("/api/org/deployment")
    def org_deployment(run: str | None = None, user: dict = Depends(require("organisation"))):
        r = get_run(run)
        history = db.deployments(r.name, user["org"])
        return {"run": r.summary(), "current": history[0] if history else None, "history": history}

    @app.post("/api/org/deployment")
    def org_deploy(body: DeployBody, run: str | None = None,
                   user: dict = Depends(require("organisation"))):
        r = get_run(run)
        versions = {v["round"]: v for v in r.models()}
        if body.round not in versions:
            raise HTTPException(404, f"Version du round {body.round} introuvable")
        if db.releases(r.name).get(body.round, {}).get("status") == "withdrawn":
            raise HTTPException(409, "Cette version a été retirée par le coordinateur.")
        model_hash = versions[body.round].get("global_model_hash")
        # Vérification d'intégrité avant déploiement, quand la chaîne est disponible.
        verified = None
        if r.chain_info().get("enabled") and body.round > 0:
            try:
                verified = verifiers.get(r).verify_global(body.round, "local")["ok"]
            except Exception:
                verified = None
        if verified is False:
            db.log(user, "modele.deploiement_refuse", f"{r.name}:{user['org']}:{body.round}",
                   reason="Hash du fichier différent de celui de la blockchain")
            raise HTTPException(409, "Déploiement refusé : le fichier ne correspond pas au hash "
                                     "enregistré sur la blockchain (falsifié).")
        dep = db.deploy(r.name, user["org"], body.round, model_hash, verified, user["sub"])
        db.log(user, "modele.deploiement", f"{r.name}:{user['org']}:{body.round}",
               details={"model_hash": model_hash, "verifie": verified})
        return dep

    # ---------------- rapports et infrastructure ----------------

    @app.get("/api/reports/ledger.csv")
    def report_csv(run: str | None = None, user: dict = Depends(require("auditor", "coordinator"))):
        r = get_run(run)
        content = ledger_csv(ledger_of(r))
        db.log(user, "rapport.export_csv", f"{r.name}:tout")
        return PlainTextResponse(content, media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="registre_{r.name}.csv"'})

    @app.get("/api/overhead")
    def overhead(run: str | None = None, user: dict = Depends(require("auditor", "coordinator"))):
        r = get_run(run)
        return {"run": r.summary(), **overhead_stats(r)}

    @app.get("/api/coord/infrastructure")
    def infrastructure(run: str | None = None, user: dict = Depends(require("coordinator"))):
        r = get_run(run)
        return {"run": r.summary(),
                "nodes": [node_status(u) for u in settings.besu_nodes],
                "ipfs": ipfs_status(settings.ipfs_api),
                "api": {"ok": True},
                "overhead": overhead_stats(r)}

    # ---------------- pilotage par le coordinateur (phase 4) ----------------

    coordinator = require("coordinator")

    def pilot(r, fn) -> dict:
        try:
            return update_control(r, fn)
        except NotControllable as e:
            raise HTTPException(409, str(e))

    def required_reason(text) -> str:
        t = (text or "").strip()
        if not t:
            raise HTTPException(422, "Le motif est obligatoire")
        if len(t) > 500:
            raise HTTPException(422, "Motif trop long (500 caractères maximum)")
        return t

    def run_state(r) -> dict:
        from src.fl.control import read_json
        return read_json(r.path / "round_state.json", {}) or {}

    def pilot_info(r) -> dict:
        ctl = read_control(r)
        return {"controllable": control_path(r) is not None and not is_finished(r),
                "launched_from_portal": control_path(r) is not None,
                "control": {k: ctl.get(k) for k in ("mode", "open_until", "quorum", "stop",
                                                     "suspended", "revoked", "version")}}

    class Reason(BaseModel):
        reason: str | None = None

    class OpenBody(BaseModel):
        count: int = 1

    class ModeBody(BaseModel):
        mode: str

    class QuorumBody(BaseModel):
        quorum: int

    @app.get("/api/coord/rounds")
    def coord_rounds(run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        g = r.global_metrics()
        df = r.clients()
        counts = {}
        if not df.empty and "decision" in df:
            for (rnd, dec), n in df.groupby(["round", "decision"]).size().items():
                counts.setdefault(int(rnd), {})[dec] = int(n)
        state = run_state(r)
        hist = state.get("history", {})
        rounds = []
        for row in g:
            if row["round"] == 0:
                continue
            h = hist.get(str(row["round"]), {})
            rounds.append({
                "round": row["round"],
                "status": row.get("round_status") or "termine",
                "reason": row.get("round_reason") or h.get("reason") or "",
                "accuracy": row["accuracy"],
                "decisions": counts.get(row["round"], {}),
                "responses": h.get("responses"),
                "transitions": h.get("transitions", []),
            })
        return {"run": r.summary(), **pilot_info(r), "state": {k: state.get(k) for k in
                ("round", "state", "mode", "updated_at", "n_rounds")}, "rounds": rounds}

    @app.post("/api/coord/rounds/open")
    def open_rounds(body: OpenBody, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        if body.count < 1:
            raise HTTPException(422, "count >= 1")
        def fn(c):
            base = max(int(c.get("open_until", 0)), r.summary()["rounds_done"])
            c["open_until"] = base + body.count
        c = pilot(r, fn)
        db.log(user, "round.ouverture", f"{r.name}:rounds", details={"jusqu_au_round": c["open_until"]})
        return pilot_info(r)

    @app.post("/api/coord/rounds/mode")
    def set_mode(body: ModeBody, run: str | None = None, user: dict = Depends(coordinator)):
        if body.mode not in ("auto", "manuel"):
            raise HTTPException(422, "mode : auto ou manuel")
        r = get_run(run)
        def fn(c):
            c["mode"] = body.mode
            # Passage en manuel : le round en cours finit, le suivant attend.
            c["open_until"] = max(int(c.get("open_until", 0)), r.summary()["rounds_done"] + 1)
        pilot(r, fn)
        db.log(user, "round.mode", f"{r.name}:rounds", details={"mode": body.mode})
        return pilot_info(r)

    @app.post("/api/coord/rounds/quorum")
    def set_quorum(body: QuorumBody, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        n = r.summary().get("n_clients") or 1
        if not 1 <= body.quorum <= n:
            raise HTTPException(422, f"Quorum entre 1 et {n}")
        pilot(r, lambda c: c.update(quorum=body.quorum))
        db.log(user, "round.quorum", f"{r.name}:rounds", details={"quorum": body.quorum})
        return pilot_info(r)

    @app.post("/api/coord/rounds/stop")
    def stop_run(body: Reason, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        reason = required_reason(body.reason)
        pilot(r, lambda c: c.update(stop=True))
        db.log(user, "run.arret", f"{r.name}:rounds", reason=reason)
        return pilot_info(r)

    # ---------- décisions ----------

    class OverrideBody(BaseModel):
        org: int
        decision: str
        factor: float | None = None
        scope: str = "next"
        reason: str | None = None

    @app.get("/api/coord/decisions")
    def coord_decisions(run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        df = r.clients()
        rows = []
        if not df.empty:
            cols = ["round", "client", "client_id", "decision", "decision_source", "decision_reason",
                    "delta_e", "agg_weight", "influence", "flagged", "drift_detected", "acc_before"]
            from api.data import _records
            rows = _records(df, cols)
        return {"run": r.summary(), **pilot_info(r), "rows": rows,
                "overrides": read_control(r).get("overrides") or {}}

    @app.post("/api/coord/decisions/override")
    def force_decision(body: OverrideBody, run: str | None = None, user: dict = Depends(coordinator)):
        if body.decision not in ("kept", "downweighted", "excluded"):
            raise HTTPException(422, "décision : kept, downweighted ou excluded")
        if body.scope not in ("next", "until_revoked"):
            raise HTTPException(422, "portée : next ou until_revoked")
        if body.decision == "downweighted" and not (body.factor and 0 < body.factor < 1):
            raise HTTPException(422, "Facteur de pondération entre 0 et 1 (exclus)")
        reason = required_reason(body.reason)
        r = get_run(run)
        n = r.summary().get("n_clients") or 0
        if not 0 <= body.org < n:
            raise HTTPException(404, f"Organisation {body.org} inconnue dans ce run")
        start = r.summary()["rounds_done"] + 1
        ov = {"decision": body.decision, "factor": body.factor, "scope": body.scope,
              "reason": reason, "from_round": start, "by": user["sub"], "at": time.time()}
        pilot(r, lambda c: c.setdefault("overrides", {}).__setitem__(str(body.org), ov))
        db.log(user, "decision.forcage", f"{r.name}:{body.org}:{start}",
               details={k: ov[k] for k in ("decision", "factor", "scope", "from_round")}, reason=reason)
        return ov

    @app.post("/api/coord/decisions/override/{org}/cancel")
    def cancel_override(org: int, body: Reason, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        reason = required_reason(body.reason)
        if str(org) not in (read_control(r).get("overrides") or {}):
            raise HTTPException(404, "Aucun forçage actif pour cette organisation")
        pilot(r, lambda c: c.get("overrides", {}).pop(str(org), None))
        db.log(user, "decision.forcage_annule", f"{r.name}:{org}:{r.summary()['rounds_done'] + 1}", reason=reason)
        return {"ok": True}

    # ---------- politique ----------

    class PolicyBody(BaseModel):
        on_drift: str
        reference_window: int
        recovery_tolerance: float
        min_factor: float
        severity_slope: float
        reason: str | None = None

    @app.get("/api/coord/policy")
    def coord_policy(run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        base = r.config().get("strategy", {})
        keys = ("on_drift", "reference_window", "recovery_tolerance", "min_factor", "severity_slope")
        initial = {k: base.get(k) for k in keys}
        changed = read_control(r).get("policy") or {}
        history = [e for e in db.audit(target_prefix=f"{r.name}:politique") if e["action"] == "politique.changement"]
        return {"run": r.summary(), **pilot_info(r), "initial": initial,
                "effective": {**initial, **{k: changed[k] for k in keys if k in changed}},
                "policies": list(POLICIES), "history": history}

    @app.put("/api/coord/policy")
    def set_policy(body: PolicyBody, run: str | None = None, user: dict = Depends(coordinator)):
        reason = required_reason(body.reason)
        settings_ = body.model_dump(exclude={"reason"})
        try:
            DriftPolicy(**settings_)                 # mêmes contrôles que le serveur FL
            DriftPolicy().update(min_factor=body.min_factor)
        except ValueError as e:
            raise HTTPException(422, str(e))
        r = get_run(run)
        previous = coord_policy(r.name, user)["effective"]
        pilot(r, lambda c: c.update(policy=settings_))
        db.log(user, "politique.changement", f"{r.name}:politique",
               details={"avant": previous, "apres": settings_,
                        "a_partir_du_round": r.summary()["rounds_done"] + 1}, reason=reason)
        return {"effective": settings_, "from_round": r.summary()["rounds_done"] + 1}

    # ---------- versions et publication ----------

    class NoteBody2(BaseModel):
        note: str | None = None

    def version_exists(r, rnd):
        if rnd not in {v["round"] for v in r.models()} or rnd == 0:
            raise HTTPException(404, f"Version du round {rnd} introuvable")

    @app.post("/api/coord/versions/{round}/publish")
    def publish(round: int, body: NoteBody2, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        version_exists(r, round)
        note = (body.note or "").strip() or None
        db.release_action(r.name, round, "publish", note, user["sub"])
        db.log(user, "version.publication", f"{r.name}:version:{round}", reason=note)
        return db.releases(r.name)[round]

    @app.post("/api/coord/versions/{round}/withdraw")
    def withdraw(round: int, body: Reason, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        version_exists(r, round)
        reason = required_reason(body.reason)
        db.release_action(r.name, round, "withdraw", reason, user["sub"])
        db.log(user, "version.retrait", f"{r.name}:version:{round}", reason=reason)
        return db.releases(r.name)[round]

    @app.post("/api/coord/versions/{round}/annotate")
    def annotate(round: int, body: NoteBody2, run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        version_exists(r, round)
        note = required_reason(body.note)
        db.release_action(r.name, round, "annotate", note, user["sub"])
        db.log(user, "version.annotation", f"{r.name}:version:{round}", reason=note)
        return db.releases(r.name)[round]

    # ---------- organisations ----------

    class StatusBody(BaseModel):
        status: str
        reason: str | None = None

    def sync_statuses_to_live_runs():
        """Reporte suspensions et révocations dans les runs pilotables en cours."""
        st = db.org_statuses()
        suspended = sorted(o for o, s in st.items() if s["status"] == "suspended")
        revoked = sorted(o for o, s in st.items() if s["status"] == "revoked")
        for summary in store.list():
            r = store.get(summary["name"])
            if control_path(r) is not None and not is_finished(r):
                try:
                    update_control(r, lambda c: c.update(suspended=suspended, revoked=revoked))
                except NotControllable:
                    pass
        return suspended, revoked

    @app.get("/api/coord/organisations")
    def coord_organisations(run: str | None = None, user: dict = Depends(coordinator)):
        r = get_run(run)
        statuses = db.org_statuses()
        registered, revoked_chain, chain_error = {}, {}, None
        if r.chain_info().get("enabled"):
            try:
                led = verifiers.ledger(r)
                registered = {x["org"]: x for x in led["registered"]}
                revoked_chain = {x["org"]: x for x in led.get("revoked", [])}
            except Exception as e:
                verifiers.forget(r.name)
                chain_error = str(e) if isinstance(e, ChainUnavailable) else type(e).__name__
        orgs = []
        for k, addr in sorted(roles().get("organisations", {}).items(), key=lambda kv: int(kv[0])):
            o = int(k)
            st = statuses.get(o)
            orgs.append({
                "org": o, "address": addr,
                "status": st["status"] if st else "active",
                "status_reason": st["reason"] if st else None,
                "status_since": st["ts"] if st else None,
                "registered_block": registered.get(o, {}).get("block"),
                "revoked_block": revoked_chain.get(o, {}).get("block"),
            })
        return {"run": r.summary(), "organisations": orgs, "chain_error": chain_error,
                "history": [e for e in db.audit(target_prefix="organisation:")]}

    @app.post("/api/coord/organisations/{org}/status")
    def set_org_status(org: int, body: StatusBody, user: dict = Depends(coordinator)):
        if body.status not in ("active", "suspended", "revoked"):
            raise HTTPException(422, "statut : active, suspended ou revoked")
        if str(org) not in roles().get("organisations", {}):
            raise HTTPException(404, f"Organisation {org} inconnue")
        reason = required_reason(body.reason)
        db.set_org_status(org, body.status, reason, user["sub"])
        suspended, revoked = sync_statuses_to_live_runs()
        db.log(user, f"organisation.{body.status}", f"organisation:{org}", reason=reason)
        return {"org": org, "status": body.status, "suspended": suspended, "revoked": revoked}

    # ---------- centre de simulation ----------

    class SimBody(BaseModel):
        scenario: str
        seed: int = 0
        n_rounds: int = 15
        mode: str = "auto"
        quorum: int = 1
        blockchain: bool = False
        blockchain_mode: str = "batch"
        ipfs: bool = False

    @app.get("/api/coord/simulation")
    def simulation_status(user: dict = Depends(coordinator)):
        s = sims.status()
        if s.get("name"):
            match = [x for x in store.list() if x["name"].startswith(s["name"] + "_")]
            s["run"] = match[0]["name"] if match else None
        return {"scenarios": [{"id": k, "label": v} for k, v in SCENARIOS.items()], "status": s}

    @app.post("/api/coord/simulation/start")
    def simulation_start(body: SimBody, user: dict = Depends(coordinator)):
        if body.scenario not in SCENARIOS:
            raise HTTPException(422, f"Scénario inconnu : {body.scenario}")
        if not 1 <= body.n_rounds <= 200:
            raise HTTPException(422, "Nombre de rounds entre 1 et 200")
        if body.mode not in ("auto", "manuel") or body.blockchain_mode not in ("batch", "per_client"):
            raise HTTPException(422, "Paramètre invalide")
        st = db.org_statuses()
        initial = {"mode": body.mode, "open_until": 1 if body.mode == "manuel" else 0,
                   "quorum": body.quorum,
                   "suspended": sorted(o for o, s in st.items() if s["status"] == "suspended"),
                   "revoked": sorted(o for o, s in st.items() if s["status"] == "revoked")}
        try:
            started = sims.start(body.model_dump(), initial)
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        db.log(user, "simulation.lancement", f"simulation:{started['name']}", details=body.model_dump())
        return started

    @app.post("/api/coord/simulation/stop")
    def simulation_stop(user: dict = Depends(coordinator)):
        try:
            res = sims.stop()
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        db.log(user, "simulation.arret", f"simulation:{res['name']}")
        return res

    # ---------------- temps réel (SSE) ----------------
    # EventSource ne peut pas envoyer d'en-tête : le jeton passe en paramètre.

    @app.get("/api/events")
    async def events(run: str | None = None, token: str = Query(...)):
        try:
            user = read_token(token, settings.secret)
        except AuthError as e:
            raise HTTPException(401, str(e))
        r = get_run(run)

        async def stream():
            last = None
            idle = 0
            while True:
                s = r.summary()
                state = (s["rounds_done"], s["live"])
                if state != last:
                    last = state
                    payload = {"type": "round", "run": s["name"], "rounds_done": s["rounds_done"],
                               "n_rounds": s["n_rounds"], "live": s["live"],
                               "role": user["role"]}
                    yield f"event: round\ndata: {json.dumps(payload)}\n\n"
                    idle = 0
                else:
                    idle += 1
                    if idle % 15 == 0:
                        yield ": keepalive\n\n"
                await asyncio.sleep(1)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


app = create_app()
