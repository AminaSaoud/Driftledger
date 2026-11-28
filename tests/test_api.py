"""Tests de l'API du portail : connexion par signature et filtrage par rôle.

La signature est faite avec eth_account.sign_message(encode_defunct(text=…)),
exactement ce que fait MetaMask avec personal_sign (EIP-191).
"""
import json

import pandas as pd
import pytest
import yaml
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi.testclient import TestClient

from api.main import create_app
from api.security import make_token, read_token, AuthError
from api.settings import Settings

ORG0, ORG1, COORD, AUDITOR, STRANGER = (Account.create() for _ in range(5))


@pytest.fixture
def client(tmp_path):
    run = tmp_path / "runs" / "E_adwin_seed0"
    run.mkdir(parents=True)
    rows = []
    for rnd in (1, 2, 3):
        for cid in (0, 1):
            drift = cid == 0 and rnd >= 2
            rows.append({
                "round": rnd, "client": cid, "client_id": f"0x{cid:064x}",
                "n_examples": 500, "acc_before": 0.5 if drift else 0.73, "f1_before": 0.7,
                "acc_after": 0.74, "f1_after": 0.73, "train_loss": 0.5,
                "decision": "downweighted" if drift else "kept",
                "agg_weight": 300 if drift else 500, "flagged": int(drift),
                "e_ref": 0.27 if drift else None, "delta_e": 0.23 if drift else None,
                # Org 0 : drift réel détecté au round 2 (alerte ouverte).
                # Org 1 : fausse alerte au round 1, sans dégradation (résolue d'office).
                "drift_detected": int((cid == 0 and rnd == 2) or (cid == 1 and rnd == 1)),
                "drift_active": int(drift), "drift_alpha": 1.0 if drift else 0.0,
            })
    pd.DataFrame(rows).to_csv(run / "metrics_clients.csv", index=False)
    pd.DataFrame([{"round": 0, "tx_kind": "deploy", "tx_hash": "0xdep", "block": 5}] + [
        {"round": r, "tx_kind": "record_round", "tx_hash": f"0xtx{r}", "block": 10 + r}
        for r in (1, 2, 3)]).to_csv(run / "chain_overhead.csv", index=False)
    pd.DataFrame([{"round": r, "accuracy": 0.7, "f1": 0.69, "loss": 0.6,
                   "global_model_hash": f"0x{r:064x}"} for r in (0, 1, 2, 3)]
                 ).to_csv(run / "metrics_global.csv", index=False)
    (run / "config_used.yaml").write_text(yaml.safe_dump({
        "fl": {"n_rounds": 3}, "data": {"n_clients": 2},
        "drift": {"enabled": True, "round": 2},
        "detection": {"enabled": True, "method": "adwin"},
        "strategy": {"on_drift": "downweight", "recovery_tolerance": 0.02},
    }))
    roles = tmp_path / "roles.json"
    roles.write_text(json.dumps({
        "coordinator": COORD.address,
        "organisations": {"0": ORG0.address, "1": ORG1.address},
        "auditors": [AUDITOR.address],
    }))
    settings = Settings(runs_dir=tmp_path / "runs", roles_file=roles, secret="test-secret",
                        token_ttl_min=60, challenge_ttl_s=60, domain="localhost:5173",
                        chain_id=1337, live_window_s=30, cors_origins=[],
                        db_path=tmp_path / "portal.sqlite")
    tc = TestClient(create_app(settings))
    tc.app_settings = settings
    return tc


def login(client, account):
    ch = client.get("/api/auth/challenge", params={"address": account.address}).json()
    sig = Account.sign_message(encode_defunct(text=ch["message"]), account.key).signature
    return client.post("/api/auth/verify", json={"address": account.address,
                                                 "signature": "0x" + bytes(sig).hex()})


def headers(client, account):
    return {"Authorization": "Bearer " + login(client, account).json()["token"]}


# ---------------- connexion ----------------

def test_login_gives_the_right_role(client):
    assert login(client, ORG1).json()["role"] == "organisation"
    assert login(client, ORG1).json()["org"] == 1
    assert login(client, COORD).json()["role"] == "coordinator"
    assert login(client, AUDITOR).json()["role"] == "auditor"


def test_challenge_message_mentions_address_chain_and_nonce(client):
    ch = client.get("/api/auth/challenge", params={"address": ORG0.address}).json()
    assert ORG0.address in ch["message"]
    assert "Chain ID: 1337" in ch["message"] and ch["nonce"] in ch["message"]


def test_unknown_address_is_refused(client):
    r = login(client, STRANGER)
    assert r.status_code == 401 and "aucun rôle" in r.json()["detail"]


def test_signature_by_another_key_is_refused(client):
    ch = client.get("/api/auth/challenge", params={"address": ORG0.address}).json()
    sig = Account.sign_message(encode_defunct(text=ch["message"]), ORG1.key).signature
    r = client.post("/api/auth/verify", json={"address": ORG0.address,
                                              "signature": "0x" + bytes(sig).hex()})
    assert r.status_code == 401


def test_challenge_is_single_use(client):
    ch = client.get("/api/auth/challenge", params={"address": ORG0.address}).json()
    sig = "0x" + bytes(Account.sign_message(encode_defunct(text=ch["message"]), ORG0.key).signature).hex()
    body = {"address": ORG0.address, "signature": sig}
    assert client.post("/api/auth/verify", json=body).status_code == 200
    assert client.post("/api/auth/verify", json=body).status_code == 401   # rejeu


def test_routes_need_a_session(client):
    assert client.get("/api/org/status").status_code == 401
    bad = {"Authorization": "Bearer a.b.c"}
    assert client.get("/api/org/status", headers=bad).status_code == 401


def test_token_tampering_and_expiry():
    t = make_token({"sub": "x", "role": "auditor"}, "s", 1)
    assert read_token(t, "s")["role"] == "auditor"
    head, body, sig = t.split(".")
    forged = make_token({"sub": "x", "role": "coordinator"}, "autre", 1).split(".")[1]
    with pytest.raises(AuthError):
        read_token(f"{head}.{forged}.{sig}", "s")
    with pytest.raises(AuthError):
        read_token(make_token({"sub": "x", "role": "auditor"}, "s", -1), "s")


# ---------------- filtrage par rôle ----------------

def test_organisation_sees_only_its_own_rows(client):
    h = headers(client, ORG0)
    rounds = client.get("/api/org/metrics", headers=h).json()["rounds"]
    assert {r["client"] for r in rounds} == {0}
    # La vérité terrain de la simulation n'est jamais exposée aux organisations.
    assert all("drift_active" not in r and "drift_alpha" not in r for r in rounds)


def test_organisation_status_and_influence(client):
    s = client.get("/api/org/status", headers=headers(client, ORG0)).json()
    assert s["status"] == "Réduit"
    assert s["last"]["influence"] == pytest.approx(300 / 800)
    assert s["run"]["rounds_done"] == 3 and s["run"]["n_rounds"] == 3
    s1 = client.get("/api/org/status", headers=headers(client, ORG1)).json()
    assert s1["status"] == "Normal"


def test_organisation_cannot_use_coordinator_routes(client):
    h = headers(client, ORG0)
    assert client.get("/api/coord/overview", headers=h).status_code == 403
    assert client.get("/api/coord/organisations/1/metrics", headers=h).status_code == 403


def test_coordinator_sees_every_organisation(client):
    h = headers(client, COORD)
    ov = client.get("/api/coord/overview", headers=h).json()
    assert [o["org"] for o in ov["organisations"]] == [0, 1]
    assert ov["organisations"][0]["alerts"] == 1
    assert client.get("/api/org/status", headers=h).status_code == 403


def test_auditor_sees_global_model_only(client):
    h = headers(client, AUDITOR)
    assert client.get("/api/global/metrics", headers=h).status_code == 200
    versions = client.get("/api/models", headers=h).json()["versions"]
    assert [v["round"] for v in versions] == [0, 1, 2, 3]
    assert client.get("/api/org/metrics", headers=h).status_code == 403
    assert client.get("/api/coord/overview", headers=h).status_code == 403


def test_run_name_cannot_escape_runs_dir(client):
    h = headers(client, AUDITOR)
    assert client.get("/api/global/metrics", params={"run": "../.."}, headers=h).status_code == 404


# ---------------- phase 2 : alertes ----------------

ALERT0 = "E_adwin_seed0:0:2"
ALERT1 = "E_adwin_seed0:1:1"


def test_alerts_are_derived_from_the_run(client):
    a0 = client.get("/api/org/alerts", headers=headers(client, ORG0)).json()["alerts"]
    assert [a["id"] for a in a0] == [ALERT0]
    assert a0[0]["status"] == "ouverte" and a0[0]["end_round"] is None
    assert a0[0]["delta_e_max"] == pytest.approx(0.23) and a0[0]["severity"] == "élevée"
    assert a0[0]["duration"] == 2 and a0[0]["decisions"] == {"downweighted": 2}

    a1 = client.get("/api/org/alerts", headers=headers(client, ORG1)).json()["alerts"]
    assert [a["id"] for a in a1] == [ALERT1]
    assert a1[0]["status"] == "resolue" and a1[0]["resolution"] == "automatique"
    assert a1[0]["no_degradation"] is True


def test_alert_lifecycle_and_audit_log(client):
    h = headers(client, ORG0)
    base = f"/api/org/alerts/{ALERT0}"
    assert client.post(f"{base}/acknowledge", headers=h).json()["status"] == "prise_en_compte"
    q = client.post(f"{base}/qualify", headers=h,
                    json={"cause": "changement_appareil", "note": "Nouveau tensiomètre"}).json()
    assert q["status"] == "qualifiee" and q["cause_label"] == "Changement d'appareil de mesure"
    assert client.post(f"{base}/comments", headers=h, json={"text": "Vérifié avec l'équipe"}).status_code == 200
    r = client.post(f"{base}/resolve", headers=h, json={"note": "Appareil recalibré"}).json()
    assert r["status"] == "resolue" and r["resolution"] == "manuelle"
    assert client.post(f"{base}/resolve", headers=h, json={}).status_code == 409

    detail = client.get(base, headers=h).json()
    assert [c["text"] for c in detail["comments"]] == ["Vérifié avec l'équipe"]
    actions = [e["action"] for e in detail["history"]]
    assert actions == ["alerte.resolution_manuelle", "alerte.commentaire",
                       "alerte.qualification", "alerte.prise_en_compte"]
    assert all(e["actor"] == ORG0.address for e in detail["history"])
    assert {x["round"] for x in detail["rounds"]} == {1, 2, 3}


def test_organisation_cannot_touch_another_organisations_alert(client):
    h1 = headers(client, ORG1)
    assert client.get(f"/api/org/alerts/{ALERT0}", headers=h1).status_code == 404
    assert client.post(f"/api/org/alerts/{ALERT0}/qualify", headers=h1,
                       json={"cause": "inconnue"}).status_code == 404
    assert client.post(f"/api/org/alerts/{ALERT0}/comments", headers=h1,
                       json={"text": "x"}).status_code == 404


def test_invalid_cause_and_empty_comment_are_refused(client):
    h = headers(client, ORG0)
    assert client.post(f"/api/org/alerts/{ALERT0}/qualify", headers=h,
                       json={"cause": "complot"}).status_code == 422
    assert client.post(f"/api/org/alerts/{ALERT0}/comments", headers=h,
                       json={"text": "   "}).status_code == 422


def test_coordinator_sees_qualifications_but_cannot_qualify(client):
    client.post(f"/api/org/alerts/{ALERT0}/qualify", headers=headers(client, ORG0),
                json={"cause": "epidemie"})
    hc = headers(client, COORD)
    alerts = client.get("/api/coord/alerts", headers=hc).json()["alerts"]
    assert {a["id"]: a["cause"] for a in alerts} == {ALERT0: "epidemie", ALERT1: None}
    assert client.post(f"/api/org/alerts/{ALERT0}/qualify", headers=hc,
                       json={"cause": "inconnue"}).status_code == 403
    audit = client.get("/api/coord/audit", headers=hc).json()["entries"]
    assert audit[0]["action"] == "alerte.qualification" and audit[0]["org"] == 0


def test_auditor_has_no_access_to_alerts(client):
    h = headers(client, AUDITOR)
    assert client.get("/api/org/alerts", headers=h).status_code == 403
    assert client.get("/api/coord/alerts", headers=h).status_code == 403


# ---------------- phase 2 : participation ----------------

def test_contributions_link_each_round_to_its_transaction(client):
    c = client.get("/api/org/contributions", headers=headers(client, ORG0)).json()
    assert [(r["round"], r["tx_hash"], r["block"]) for r in c["rounds"]] == [
        (1, "0xtx1", 11), (2, "0xtx2", 12), (3, "0xtx3", 13)]
    assert c["rounds"][1]["decision"] == "downweighted"
    assert all("drift_active" not in r for r in c["rounds"])
    assert c["ipfs_gateway"].startswith("http")


# ---------------- phase 3 : registre, vérification, déploiement ----------------

from types import SimpleNamespace

from api.main import create_app as _create_app


class FakeVerifier:
    """Remplace RunVerifier : mêmes réponses, sans blockchain."""
    falsified_round = 3

    def __init__(self, run_dir):
        self.w3 = SimpleNamespace(eth=SimpleNamespace(chain_id=1337, block_number=42))
        self.f = SimpleNamespace(lastCommittedRound=lambda: SimpleNamespace(call=lambda: 3))

    def ledger(self):
        ups = [{"round": r, "client_id": f"0x{o:064x}", "org": o, "model_hash": f"0x{r}{o}",
                "acc_before": 0.7, "acc_after": 0.74, "f1_after": 0.73, "drift_detected": False,
                "decision": "kept", "ipfs_cid": "bafk", "signature_valid": True, "block": 10 + r,
                "tx_hash": f"0xtx{r}", "timestamp": 1_700_000_000 + r} for r in (1, 2, 3) for o in (0, 1)]
        rounds = [{"round": r, "global_model_hash": f"0x{r:064x}", "global_model_cid": "bafy",
                   "n_clients": 2, "n_kept": 2, "block": 10 + r, "tx_hash": f"0xtx{r}",
                   "timestamp": 1_700_000_000 + r} for r in (1, 2, 3)]
        return {"contract": "0xabc", "chain_id": 1337, "server": "0xserver",
                "last_committed_round": 3, "updates": ups, "rounds": rounds, "registered": []}

    def _res(self, rnd, org, ok):
        return {"round": rnd, "org": org, "ok": ok, "verdict": "intègre" if ok else "falsifié"}

    def verify_global(self, rnd, source="local"):
        if rnd > 3:
            raise KeyError(f"Round {rnd} absent du registre")
        return self._res(rnd, None, rnd != self.falsified_round)

    def verify_local(self, rnd, org, source="local"):
        return self._res(rnd, org, True)

    def tamper_demo(self, rnd, org=None):
        return self._res(rnd, org, False)

    def verify_all(self, source="local"):
        return {"source": source, "global_ok": 2, "global_total": 3, "local_ok": 6, "local_total": 6,
                "signatures_ok": 6, "signatures_total": 6, "failures": [], "duration_s": 0.1}


@pytest.fixture
def chain_client(client, tmp_path):
    """Même run que `client`, enregistré « sur la chaîne » (vérificateur simulé)."""
    run = tmp_path / "runs" / "E_adwin_seed0"
    (run / "chain.json").write_text(json.dumps({"enabled": True, "address": "0xabc", "mode": "batch"}))
    (run / "models").mkdir()
    (run / "models" / "round_002_global.npz").write_bytes(b"npz")
    return TestClient(_create_app(client.app_settings, verifier_factory=FakeVerifier))


def test_ledger_and_trace_are_readable_by_every_role(chain_client):
    for acct in (ORG0, COORD, AUDITOR):
        h = headers(chain_client, acct)
        assert len(chain_client.get("/api/ledger", headers=h).json()["updates"]) == 6
    t = chain_client.get("/api/trace", params={"round": 2}, headers=headers(chain_client, AUDITOR)).json()
    assert t["commit"]["round"] == 2 and t["received_model_hash"] == f"0x{1:064x}"
    assert [c["org"] for c in t["clients"]] == [0, 1]
    assert chain_client.get("/api/trace", params={"round": 9},
                            headers=headers(chain_client, AUDITOR)).status_code == 404


def test_organisation_verifies_global_and_only_its_own_local_models(chain_client):
    h = headers(chain_client, ORG0)
    assert chain_client.post("/api/verify", headers=h, json={"round": 2}).json()["verdict"] == "intègre"
    assert chain_client.post("/api/verify", headers=h, json={"round": 2, "org": 0}).json()["ok"]
    assert chain_client.post("/api/verify", headers=h, json={"round": 2, "org": 1}).status_code == 403
    assert chain_client.post("/api/verify/tamper", headers=h, json={"round": 2, "org": 1}).status_code == 403
    assert chain_client.post("/api/verify", headers=h, json={"round": 2, "source": "ftp"}).status_code == 422
    assert chain_client.post("/api/verify", headers=h, json={"round": 9}).status_code == 404


def test_tamper_demo_is_reported_as_falsified(chain_client):
    r = chain_client.post("/api/verify/tamper", headers=headers(chain_client, AUDITOR), json={"round": 2})
    assert r.json()["verdict"] == "falsifié"


def test_verify_all_is_for_auditors_and_coordinator_and_is_logged(chain_client):
    assert chain_client.post("/api/verify/all", headers=headers(chain_client, ORG0)).status_code == 403
    res = chain_client.post("/api/verify/all", headers=headers(chain_client, AUDITOR)).json()
    assert res["local_ok"] == 6
    audit = chain_client.get("/api/coord/audit", headers=headers(chain_client, COORD)).json()["entries"]
    assert audit[0]["action"] == "verification.complete" and audit[0]["role"] == "auditor"


def test_deployment_is_verified_and_falsified_versions_are_refused(chain_client):
    h = headers(chain_client, ORG0)
    assert chain_client.get("/api/org/deployment", headers=h).json()["current"] is None
    d = chain_client.post("/api/org/deployment", headers=h, json={"round": 2}).json()
    assert d["round"] == 2 and d["verified"] is True
    # Le round 3 est « falsifié » dans le vérificateur simulé : refus et trace.
    assert chain_client.post("/api/org/deployment", headers=h, json={"round": 3}).status_code == 409
    cur = chain_client.get("/api/org/deployment", headers=h).json()
    assert cur["current"]["round"] == 2 and len(cur["history"]) == 1
    actions = [e["action"] for e in chain_client.get(
        "/api/coord/audit", headers=headers(chain_client, COORD)).json()["entries"]]
    assert actions[:2] == ["modele.deploiement_refuse", "modele.deploiement"]
    # Chaque organisation a sa propre version déployée.
    assert chain_client.get("/api/org/deployment", headers=headers(chain_client, ORG1)).json()["current"] is None


def test_csv_report_and_model_download(chain_client):
    h = headers(chain_client, AUDITOR)
    r = chain_client.get("/api/reports/ledger.csv", headers=h)
    lines = r.text.strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv")
    assert lines[0].startswith("type,round,organisation") and len(lines) == 1 + 6 + 3
    assert chain_client.get("/api/reports/ledger.csv", headers=headers(chain_client, ORG0)).status_code == 403
    f = chain_client.get("/api/models/2/file", headers=headers(chain_client, ORG0))
    assert f.status_code == 200 and f.content == b"npz"
    assert chain_client.get("/api/models/7/file", headers=h).status_code == 404


def test_run_without_chain_says_so(client):
    s = client.get("/api/chain/status", headers=headers(client, AUDITOR)).json()
    assert s == {"available": False, "recorded": False,
                 "reason": "Ce run n'a pas été enregistré sur la blockchain."}
    assert client.get("/api/ledger", headers=headers(client, AUDITOR)).status_code == 503


# ---------------- phase 4 : pilotage par le coordinateur ----------------

from src.fl.control import read_json as _read_json


class FakeSims:
    def __init__(self):
        self.started = []

    def status(self):
        return {"running": bool(self.started), "name": self.started[-1]["name"] if self.started else None}

    def start(self, params, initial):
        if self.started:
            raise RuntimeError("Un run est déjà en cours")
        self.started.append({"name": f"sim-{params['scenario']}-test", "params": params, "initial": initial})
        return self.started[-1]

    def stop(self):
        if not self.started:
            raise RuntimeError("Aucun run en cours.")
        return {"stopping": True, "name": self.started[-1]["name"]}


@pytest.fixture
def pilot(client, tmp_path):
    """Run « en cours » lancé depuis le portail (3 rounds faits sur 10)."""
    src = tmp_path / "runs" / "E_adwin_seed0"
    live = tmp_path / "runs" / "sim-E-test_adwin_seed0"
    live.mkdir()
    for f in ("metrics_clients.csv", "metrics_global.csv"):
        (live / f).write_bytes((src / f).read_bytes())
    ctl = tmp_path / "control" / "sim-E-test.json"
    ctl.parent.mkdir()
    ctl.write_text(json.dumps({"mode": "auto"}))
    cfg = yaml.safe_load((src / "config_used.yaml").read_text())
    cfg["fl"]["n_rounds"] = 10
    cfg["control_file"] = str(ctl)
    cfg["strategy"].update(reference_window=3, min_factor=0.05, severity_slope=2.0)
    (live / "config_used.yaml").write_text(yaml.safe_dump(cfg))
    sims = FakeSims()
    tc = TestClient(_create_app(client.app_settings, simulation_manager=sims))
    tc.ctl, tc.sims, tc.live = ctl, sims, {"run": "sim-E-test_adwin_seed0"}
    return tc


def test_rounds_can_be_opened_in_manual_mode(pilot):
    h = headers(pilot, COORD)
    info = pilot.get("/api/coord/rounds", params=pilot.live, headers=h).json()
    assert info["controllable"] is True and len(info["rounds"]) == 3
    pilot.post("/api/coord/rounds/mode", params=pilot.live, headers=h, json={"mode": "manuel"})
    c = _read_json(pilot.ctl)
    assert c["mode"] == "manuel" and c["open_until"] == 4
    pilot.post("/api/coord/rounds/open", params=pilot.live, headers=h, json={"count": 2})
    assert _read_json(pilot.ctl)["open_until"] == 6
    assert pilot.post("/api/coord/rounds/quorum", params=pilot.live, headers=h,
                      json={"quorum": 9}).status_code == 422
    assert pilot.post("/api/coord/rounds/stop", params=pilot.live, headers=h, json={}).status_code == 422
    pilot.post("/api/coord/rounds/stop", params=pilot.live, headers=h, json={"reason": "fin de la démo"})
    assert _read_json(pilot.ctl)["stop"] is True


def test_finished_or_unmanaged_runs_cannot_be_piloted(pilot):
    h = headers(pilot, COORD)
    r = pilot.post("/api/coord/rounds/open", headers=h, params={"run": "E_adwin_seed0"}, json={})
    assert r.status_code == 409 and "portail" in r.json()["detail"]
    assert pilot.post("/api/coord/rounds/open", params=pilot.live, headers=headers(pilot, ORG0),
                      json={}).status_code == 403


def test_forced_decision_needs_a_reason_and_targets_the_next_round(pilot):
    h = headers(pilot, COORD)
    body = {"org": 1, "decision": "excluded", "scope": "next"}
    assert pilot.post("/api/coord/decisions/override", params=pilot.live, headers=h, json=body).status_code == 422
    ov = pilot.post("/api/coord/decisions/override", params=pilot.live, headers=h,
                    json={**body, "reason": "contrôle qualité"}).json()
    assert ov["from_round"] == 4 and _read_json(pilot.ctl)["overrides"]["1"]["decision"] == "excluded"
    assert pilot.post("/api/coord/decisions/override", params=pilot.live, headers=h,
                      json={"org": 0, "decision": "downweighted", "factor": 1.5, "reason": "x"}).status_code == 422
    d = pilot.get("/api/coord/decisions", params=pilot.live, headers=h).json()
    assert "1" in d["overrides"] and {r["client"] for r in d["rows"]} == {0, 1}
    pilot.post("/api/coord/decisions/override/1/cancel", params=pilot.live, headers=h, json={"reason": "levé"})
    assert _read_json(pilot.ctl)["overrides"] == {}
    actions = [e["action"] for e in pilot.get("/api/coord/audit", params=pilot.live, headers=h).json()["entries"]]
    assert actions[:2] == ["decision.forcage_annule", "decision.forcage"]


def test_policy_change_is_validated_and_audited(pilot):
    h = headers(pilot, COORD)
    body = {"on_drift": "exclude", "reference_window": 3, "recovery_tolerance": 0.03,
            "min_factor": 0.05, "severity_slope": 2.0, "reason": "drift sévère confirmé"}
    assert pilot.put("/api/coord/policy", params=pilot.live, headers=h,
                     json={**body, "on_drift": "ignorer"}).status_code == 422
    assert pilot.put("/api/coord/policy", params=pilot.live, headers=h,
                     json={**body, "min_factor": 0}).status_code == 422
    res = pilot.put("/api/coord/policy", params=pilot.live, headers=h, json=body).json()
    assert res["from_round"] == 4 and _read_json(pilot.ctl)["policy"]["on_drift"] == "exclude"
    p = pilot.get("/api/coord/policy", params=pilot.live, headers=h).json()
    assert p["initial"]["on_drift"] == "downweight" and p["effective"]["on_drift"] == "exclude"
    assert p["history"][0]["details"]["avant"]["on_drift"] == "downweight"


def test_versions_publish_withdraw_and_deployment_refusal(pilot):
    h = headers(pilot, COORD)
    assert pilot.post("/api/coord/versions/2/publish", headers=h,
                      json={"note": "validée"}).json()["status"] == "published"
    pilot.post("/api/coord/versions/3/annotate", headers=h, json={"note": "légère baisse"})
    assert pilot.post("/api/coord/versions/3/withdraw", headers=h, json={}).status_code == 422
    assert pilot.post("/api/coord/versions/3/withdraw", headers=h,
                      json={"reason": "précision insuffisante"}).json()["status"] == "withdrawn"
    assert pilot.post("/api/coord/versions/9/publish", headers=h, json={}).status_code == 404
    v = {x["round"]: x["release"] for x in pilot.get("/api/models", headers=headers(pilot, ORG0)).json()["versions"]}
    assert v[2]["status"] == "published" and v[3]["status"] == "withdrawn"
    assert v[3]["notes"][0]["text"] == "légère baisse"
    r = pilot.post("/api/org/deployment", headers=headers(pilot, ORG0), json={"round": 3})
    assert r.status_code == 409 and "retirée" in r.json()["detail"]


def test_suspension_reaches_live_runs_and_revocation_blocks_login(pilot):
    h = headers(pilot, COORD)
    pilot.post("/api/coord/organisations/0/status", headers=h, json={"status": "suspended", "reason": "panne"})
    assert _read_json(pilot.ctl)["suspended"] == [0]
    org1 = headers(pilot, ORG1)                              # session ouverte avant la révocation
    pilot.post("/api/coord/organisations/1/status", headers=h,
               json={"status": "revoked", "reason": "clé compromise"})
    assert _read_json(pilot.ctl)["revoked"] == [1]
    assert login(pilot, ORG1).status_code == 401
    assert pilot.get("/api/org/status", headers=org1).status_code == 401
    orgs = {o["org"]: o for o in pilot.get("/api/coord/organisations", params=pilot.live,
                                           headers=h).json()["organisations"]}
    assert orgs[1]["status"] == "revoked" and orgs[0]["status_reason"] == "panne"
    pilot.post("/api/coord/organisations/1/status", headers=h, json={"status": "active", "reason": "nouvelle clé"})
    assert login(pilot, ORG1).status_code == 200 and _read_json(pilot.ctl)["revoked"] == []
    assert pilot.post("/api/coord/organisations/7/status", headers=h,
                      json={"status": "active", "reason": "x"}).status_code == 404


def test_simulation_centre(pilot):
    h = headers(pilot, COORD)
    pilot.post("/api/coord/organisations/0/status", headers=h, json={"status": "suspended", "reason": "panne"})
    assert pilot.post("/api/coord/simulation/start", headers=h, json={"scenario": "Z"}).status_code == 422
    s = pilot.post("/api/coord/simulation/start", headers=h,
                   json={"scenario": "E", "n_rounds": 5, "mode": "manuel", "quorum": 2}).json()
    assert s["initial"] == {"mode": "manuel", "open_until": 1, "quorum": 2, "suspended": [0], "revoked": []}
    assert pilot.post("/api/coord/simulation/start", headers=h, json={"scenario": "A"}).status_code == 409
    st = pilot.get("/api/coord/simulation", headers=h).json()
    assert st["status"]["run"] == "sim-E-test_adwin_seed0" and len(st["scenarios"]) == 5
    assert pilot.post("/api/coord/simulation/stop", headers=h).json()["stopping"] is True
    assert pilot.get("/api/coord/simulation", headers=headers(pilot, AUDITOR)).status_code == 403
