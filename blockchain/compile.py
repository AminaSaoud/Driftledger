"""Compile le contrat DriftLedger avec l'image Docker officielle de solc.

Usage (depuis la racine du dépôt) :
    python blockchain/compile.py

Écrit blockchain/build/DriftLedger.json (ABI + bytecode + métadonnées).
Ce fichier est versionné : un run FL n'a besoin ni de solc ni de Docker pour
déployer le contrat, seulement d'un nœud Besu joignable.

La cible EVM est « paris » : elle n'utilise pas l'opcode PUSH0 (Shanghai),
ce qui reste compatible avec la genèse Besu (London).
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SOLC_VERSION = "0.8.24"
EVM_VERSION = "paris"
OPTIMIZER_RUNS = 200

ROOT = Path(__file__).resolve().parent
SOURCE = Path("contracts") / "DriftLedger.sol"
OUT = ROOT / "build" / "DriftLedger.json"


def main() -> int:
    cmd = [
        "docker", "run", "--rm", "-v", f"{ROOT}:/src", "-w", "/src",
        f"ethereum/solc:{SOLC_VERSION}",
        "--combined-json", "abi,bin",
        "--optimize", "--optimize-runs", str(OPTIMIZER_RUNS),
        "--evm-version", EVM_VERSION,
        SOURCE.as_posix(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        print("Échec de la compilation (Docker est-il lancé ?)", file=sys.stderr)
        return 1

    compiled = json.loads(res.stdout)["contracts"]
    key = next(k for k in compiled if k.endswith(":DriftLedger"))
    abi = compiled[key]["abi"]
    if isinstance(abi, str):            # anciennes versions de solc : ABI en texte
        abi = json.loads(abi)

    # Fins de ligne normalisées : git (core.autocrlf) peut réécrire le .sol en
    # CRLF sous Windows sans que le contrat change.
    source_bytes = (ROOT / SOURCE).read_bytes().replace(b"\r\n", b"\n")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "contractName": "DriftLedger",
        "solcVersion": SOLC_VERSION,
        "evmVersion": EVM_VERSION,
        "optimizerRuns": OPTIMIZER_RUNS,
        "sourceSha256": hashlib.sha256(source_bytes).hexdigest(),
        "abi": abi,
        "bytecode": "0x" + compiled[key]["bin"],
    }, indent=2), encoding="utf-8")
    print(f"Contrat compilé -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
