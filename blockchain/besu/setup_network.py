"""Génère un réseau Besu privé QBFT à 4 validateurs (un par organisation).

Usage (depuis la racine du dépôt, Docker lancé) :
    python blockchain/besu/setup_network.py [--block-period 1] [--force]

Produit dans blockchain/besu/ (fichiers ignorés par git, ils contiennent des
clés privées) :
- network/genesis.json        genèse QBFT (validateurs dans extraData)
- network/node1..4/key        clé privée de chaque nœud validateur
- .env                        BOOTNODE_ENODE (lu par docker compose) et
                              DRIFTLEDGER_PRIVATE_KEY (compte du serveur FL,
                              lu par src/chain/ledger.py)
- network/clients/client_K.key  clé privée de l'organisation K : le client FL K
                              signe le hash de son modèle avec (identité niveau 2)
- network/clients/addresses.json  adresses publiques des clients, que le serveur
                              enregistre dans le contrat (il ne voit jamais leurs clés)

- network/roles.json          rôles du portail web (coordinateur, organisations,
                              auditeurs) pour la connexion MetaMask
- network/auditor/auditor.key clé du compte auditeur (à importer dans MetaMask)

Les clés clients sont générées si le dossier clients/ est absent, même quand le
réseau existe déjà (la chaîne n'est alors pas remise à zéro). Les rôles du
portail sont (ré)écrits à chaque exécution.

Le réseau est « free gas » : zeroBaseFee + --min-gas-price=0. Le compte du
serveur est quand même doté dans la genèse.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from eth_account import Account

BESU_IMAGE = "hyperledger/besu:26.11.2"
CHAIN_ID = 1337
N_VALIDATORS = 4
NODE1_IP = "172.16.239.11"     # doit correspondre à docker-compose.yml

HERE = Path(__file__).resolve().parent
NETWORK = HERE / "network"
CLIENTS = NETWORK / "clients"
ENV_FILE = HERE / ".env"


def generate_client_keys(n_clients: int) -> None:
    """Une clé par organisation cliente ; seules les adresses sont partagées."""
    CLIENTS.mkdir(parents=True, exist_ok=True)
    addresses = {}
    for k in range(n_clients):
        acct = Account.create()
        (CLIENTS / f"client_{k}.key").write_text(
            "0x" + acct.key.hex().removeprefix("0x") + "\n", encoding="utf-8"
        )
        addresses[str(k)] = acct.address
    (CLIENTS / "addresses.json").write_text(json.dumps(addresses, indent=2), encoding="utf-8")
    print(f"{n_clients} clés clients générées dans {CLIENTS}")


def _env_values() -> dict:
    if not ENV_FILE.exists():
        return {}
    out = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def write_portal_roles() -> None:
    """Rôles du portail web (connexion MetaMask) : network/roles.json.

    - coordinator : l'adresse du serveur FL (même clé que celle qui signe
      les transactions) ;
    - organisations : les adresses des clients (addresses.json) ;
    - auditors : un compte auditeur généré ici (network/auditor/auditor.key),
      à importer dans MetaMask pour le portail Auditeur.
    Ajoute aussi DRIFTLEDGER_API_SECRET (signature des sessions) au .env.
    """
    env = _env_values()
    server_key = env.get("DRIFTLEDGER_PRIVATE_KEY")
    if not server_key or not (CLIENTS / "addresses.json").exists():
        return
    auditor_dir = NETWORK / "auditor"
    auditor_key = auditor_dir / "auditor.key"
    if not auditor_key.exists():
        auditor_dir.mkdir(parents=True, exist_ok=True)
        acct = Account.create()
        auditor_key.write_text("0x" + acct.key.hex().removeprefix("0x") + "\n", encoding="utf-8")
    auditor = Account.from_key(auditor_key.read_text(encoding="utf-8").strip())
    roles = {
        "coordinator": Account.from_key(server_key).address,
        "organisations": json.loads((CLIENTS / "addresses.json").read_text(encoding="utf-8")),
        "auditors": [auditor.address],
    }
    (NETWORK / "roles.json").write_text(json.dumps(roles, indent=2), encoding="utf-8")
    if "DRIFTLEDGER_API_SECRET" not in env:
        import secrets
        with open(ENV_FILE, "a", encoding="utf-8") as f:
            f.write(f"DRIFTLEDGER_API_SECRET={secrets.token_hex(32)}\n")
    print(f"Rôles du portail écrits dans {NETWORK / 'roles.json'}")


def qbft_config(block_period: int, server_address: str) -> dict:
    return {
        "genesis": {
            "config": {
                "chainId": CHAIN_ID,
                "berlinBlock": 0,
                "londonBlock": 0,
                "zeroBaseFee": True,
                "qbft": {
                    "blockperiodseconds": block_period,
                    "epochlength": 30000,
                    "requesttimeoutseconds": max(4, 2 * block_period),
                },
            },
            "nonce": "0x0",
            "timestamp": "0x58ee40ba",
            "gasLimit": "0x1fffffffffffff",
            "difficulty": "0x1",
            "mixHash": "0x63746963616c2062797a616e74696e65206661756c7420746f6c6572616e6365",
            "coinbase": "0x0000000000000000000000000000000000000000",
            "alloc": {
                server_address[2:].lower(): {"balance": "0xad78ebc5ac6200000"},
            },
        },
        "blockchain": {"nodes": {"generate": True, "count": N_VALIDATORS}},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--block-period", type=int, default=1,
                    help="secondes entre deux blocs QBFT (défaut : 1)")
    ap.add_argument("--n-clients", type=int, default=4,
                    help="nombre d'organisations clientes (= data.n_clients)")
    ap.add_argument("--force", action="store_true",
                    help="régénère le réseau (nouvelles clés, chaîne remise à zéro)")
    args = ap.parse_args()

    if NETWORK.exists() and not args.force:
        if not (CLIENTS / "addresses.json").exists():
            generate_client_keys(args.n_clients)
        write_portal_roles()
        print(f"{NETWORK} existe déjà (utilisez --force pour régénérer).")
        return 0
    shutil.rmtree(NETWORK, ignore_errors=True)
    NETWORK.mkdir(parents=True)

    server = Account.create()
    tmp = NETWORK / "_generate"
    tmp.mkdir()
    (tmp / "qbftConfigFile.json").write_text(
        json.dumps(qbft_config(args.block_period, server.address), indent=2),
        encoding="utf-8",
    )
    res = subprocess.run([
        "docker", "run", "--rm", "-v", f"{tmp}:/data", BESU_IMAGE,
        "operator", "generate-blockchain-config",
        "--config-file=/data/qbftConfigFile.json",
        "--to=/data/out", "--private-key-file-name=key",
    ], capture_output=True, text=True)
    # Besu 26.x écrit tous les fichiers puis renvoie parfois l'erreur
    # « Output directory already exists » : on juge sur les fichiers produits.
    keys_dir = tmp / "out" / "keys"
    generated = (tmp / "out" / "genesis.json").exists() and keys_dir.exists() and \
        len([p for p in keys_dir.iterdir() if p.is_dir()]) == N_VALIDATORS
    if not generated:
        print(res.stdout, res.stderr, file=sys.stderr)
        print("Échec de la génération (Docker est-il lancé ?)", file=sys.stderr)
        return 1

    shutil.copy(tmp / "out" / "genesis.json", NETWORK / "genesis.json")
    key_dirs = sorted(p for p in (tmp / "out" / "keys").iterdir() if p.is_dir())
    for i, kd in enumerate(key_dirs, start=1):
        node = NETWORK / f"node{i}"
        node.mkdir()
        shutil.copy(kd / "key", node / "key")
        shutil.copy(kd / "key.pub", node / "key.pub")
    shutil.rmtree(tmp)

    generate_client_keys(args.n_clients)

    node1_pub = (NETWORK / "node1" / "key.pub").read_text().strip()
    node1_pub = node1_pub[2:] if node1_pub.startswith("0x") else node1_pub
    ENV_FILE.write_text(
        "# Généré par setup_network.py : NE PAS versionner (clé privée).\n"
        f"BOOTNODE_ENODE=enode://{node1_pub}@{NODE1_IP}:30303\n"
        f"DRIFTLEDGER_PRIVATE_KEY=0x{server.key.hex().removeprefix('0x')}\n",
        encoding="utf-8",
    )
    write_portal_roles()
    print(f"Réseau QBFT généré : {N_VALIDATORS} validateurs, chainId {CHAIN_ID}, "
          f"bloc toutes les {args.block_period} s")
    print(f"Compte serveur FL : {server.address}")
    print("Démarrage : cd blockchain/besu ; docker compose up -d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
