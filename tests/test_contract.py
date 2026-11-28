"""Tests du contrat DriftLedger sur le réseau Besu local (ignorés sans réseau)."""
import hashlib
from pathlib import Path

import pytest
from eth_account import Account
from web3 import Web3

from src.chain.identity import client_digest, recover_signer, sign_digest
from src.chain.ledger import load_contract_info

H = lambda s: Web3.keccak(text=s)          # bytes32 de test
CID = "bafkreigh2akiscaildcqabsyg3dfr6chu3fgpregiymsck7e7aqa4s52zy"


def rec(client, **overrides):
    r = {
        "clientId": H(client), "modelHash": H("model-" + client),
        "accBefore": 7200, "accAfter": 7400, "f1After": 7300,
        "driftDetected": False, "decision": 0, "ipfsCid": "", "signature": b"",
    }
    r.update(overrides)
    return tuple(r.values())


def send(ledger, rnd, *calls):
    return ledger._send_all(rnd, list(calls))


def assert_reverts(fn, error_signature, sender):
    """L'appel doit échouer avec l'erreur personnalisée donnée (sélecteur 4 octets)."""
    selector = Web3.keccak(text=error_signature)[:4].hex().removeprefix("0x")
    with pytest.raises(Exception) as exc:
        fn.call({"from": sender})
    blob = " ".join(str(a) for a in (getattr(exc.value, "data", ""), *exc.value.args))
    assert selector in blob, f"{error_signature} attendu, obtenu : {blob}"


def signed_rec(led, rnd, client, key, **overrides):
    """ClientRecord signé par `key` pour ce contrat et ce round."""
    cid_hex, mh = "0x" + H(client).hex().removeprefix("0x"), "0x" + H("model-" + client).hex().removeprefix("0x")
    sig = sign_digest(key, client_digest(led.chain_id, led.address, rnd, cid_hex, mh))
    return rec(client, signature=bytes.fromhex(sig[2:]), **overrides)


def test_compiled_artifact_matches_source():
    info = load_contract_info("blockchain/build/DriftLedger.json")
    # Indépendant des fins de ligne (git core.autocrlf sous Windows).
    src = Path("blockchain/contracts/DriftLedger.sol").read_bytes().replace(b"\r\n", b"\n")
    assert info["sourceSha256"] == hashlib.sha256(src).hexdigest(), \
        "build/ périmé : relancez python blockchain/compile.py"


def test_per_client_record_then_commit(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    send(led, 1,
         ("client_update", f.recordClientUpdate(1, rec("c0", driftDetected=True, decision=1, ipfsCid=CID))),
         ("commit_round", f.commitRound(1, H("global-1"), 0, CID)))

    assert f.localModelOf(1, H("c0")).call() == H("model-c0")
    assert f.verifyGlobal(1, H("global-1")).call() is True
    assert f.verifyGlobal(1, H("autre")).call() is False
    assert f.verifyLocal(1, H("c0"), H("model-c0")).call() is True
    assert f.lastCommittedRound().call() == 1
    assert f.globalModelCidOf(1).call() == CID

    [ev] = led.contract.events.ClientUpdate().get_logs(from_block=led.deploy_row["block"])
    assert ev.args.round == 1 and ev.args.driftDetected is True and ev.args.decision == 1
    assert ev.args.ipfsCid == CID
    assert ev.args.signatureValid is False          # client non enregistré, pas de signature
    [rc] = led.contract.events.RoundCommitted().get_logs(from_block=led.deploy_row["block"])
    assert rc.args.nClients == 1 and rc.args.nKept == 0 and rc.args.globalModelCid == CID


def test_batch_round_in_one_transaction(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    recs = [rec("c0"), rec("c1"), rec("c2", decision=2)]
    [row] = send(led, 3, ("record_round", f.recordRound(3, recs, H("global-3"), 3, "")))
    assert f.clientCount(3).call() == 3
    assert f.verifyGlobal(3, H("global-3")).call() is True
    assert row["gas_used"] > 0


def test_valid_client_signature_is_accepted(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    client = Account.create()
    send(led, 0, ("register", f.registerClients([H("c0")], [client.address])))
    assert f.clientAddressOf(H("c0")).call() == client.address

    r = signed_rec(led, 1, "c0", client.key)
    # Le digest Python et celui du contrat sont identiques.
    assert f.recoverSigner(1, H("c0"), H("model-c0"), r[-1]).call() == client.address
    send(led, 1, ("client_update", f.recordClientUpdate(1, r)))
    assert f.signatureValidOf(1, H("c0")).call() is True
    [ev] = led.contract.events.ClientUpdate().get_logs(from_block=led.deploy_row["block"])
    assert ev.args.signatureValid is True


def test_forged_or_replayed_signatures_are_flagged(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    client, attacker = Account.create(), Account.create()
    send(led, 0, ("register", f.registerClients([H("c0"), H("c1")],
                                                [client.address, client.address])))
    # Signée par une autre clé que celle enregistrée.
    forged = signed_rec(led, 1, "c0", attacker.key)
    # Signature valide du client, mais pour un AUTRE round (rejeu).
    replayed = signed_rec(led, 2, "c1", client.key)
    send(led, 1, ("a", f.recordClientUpdate(1, forged)),
                 ("b", f.recordClientUpdate(1, replayed)))
    assert f.signatureValidOf(1, H("c0")).call() is False
    assert f.signatureValidOf(1, H("c1")).call() is False


def test_python_and_contract_digests_match(new_ledger):
    led = new_ledger()
    cid_hex = "0x" + H("c7").hex().removeprefix("0x")
    mh = "0x" + H("m7").hex().removeprefix("0x")
    py = client_digest(led.chain_id, led.address, 7, cid_hex, mh)
    assert led.contract.functions.clientDigest(7, H("c7"), H("m7")).call() == py
    key = Account.create()
    assert recover_signer(py, sign_digest(key.key, py)) == key.address


def test_only_server_can_write(new_ledger):
    led = new_ledger()
    stranger = Account.create().address
    f = led.contract.functions
    assert_reverts(f.recordClientUpdate(1, rec("c0")), "NotServer()", stranger)
    assert_reverts(f.registerClients([H("c0")], [stranger]), "NotServer()", stranger)


def test_duplicates_and_writes_after_commit_are_refused(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    send(led, 1, ("client_update", f.recordClientUpdate(1, rec("c0"))))
    assert_reverts(f.recordClientUpdate(1, rec("c0")),
                   "DuplicateClient(uint32,bytes32)", led.server)
    send(led, 1, ("commit_round", f.commitRound(1, H("g"), 1, "")))
    assert_reverts(f.recordClientUpdate(1, rec("c1")),
                   "RoundAlreadyCommitted(uint32)", led.server)
    assert_reverts(f.commitRound(1, H("g"), 1, ""),
                   "RoundAlreadyCommitted(uint32)", led.server)


def test_invalid_values_are_refused(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    assert_reverts(f.recordClientUpdate(1, rec("c0", accBefore=10001)),
                   "InvalidRecord()", led.server)
    assert_reverts(f.recordClientUpdate(1, rec("c0", decision=3)),
                   "InvalidRecord()", led.server)
    assert_reverts(f.commitRound(1, b"\x00" * 32, 0, ""), "InvalidRecord()", led.server)
    assert_reverts(f.registerClients([H("c0")], []), "InvalidRecord()", led.server)


def test_revoked_client_signatures_become_invalid(new_ledger):
    led = new_ledger()
    f = led.contract.functions
    client = Account.create()
    send(led, 0, ("register", f.registerClients([H("c0")], [client.address])))
    send(led, 0, ("revoke", f.revokeClient(H("c0"))))
    assert int(f.clientAddressOf(H("c0")).call(), 16) == 0
    [ev] = led.contract.events.ClientRevoked().get_logs(from_block=led.deploy_row["block"])
    assert ev.args.previousAccount == client.address
    # Même signature valide du client : enregistrée comme invalide après révocation.
    send(led, 1, ("client_update", f.recordClientUpdate(1, signed_rec(led, 1, "c0", client.key))))
    assert f.signatureValidOf(1, H("c0")).call() is False
    # Révoquer un client inconnu est refusé ; seul le serveur peut révoquer.
    assert_reverts(f.revokeClient(H("inconnu")), "InvalidRecord()", led.server)
    assert_reverts(f.revokeClient(H("c0")), "NotServer()", Account.create().address)
