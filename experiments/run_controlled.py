"""Lance un run piloté par le portail (centre de simulation du coordinateur).

Usage (depuis la racine du dépôt) :
    python experiments/run_controlled.py --scenario E --name sim-E-xxx \
        --control portal_data/control/sim-E-xxx.json [--seed 0] [--n-rounds 15] \
        [--blockchain --mode batch] [--ipfs]

Le fichier de contrôle est relu par le serveur FL à chaque round (src/fl/control.py).
Son chemin est enregistré dans config_used.yaml du run : le portail le retrouve
ainsi pour tout run qu'il a lancé.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config  # noqa: E402
from src.fl.simulation import run_experiment  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Run FL piloté par le portail")
    ap.add_argument("--scenario", required=True, help="A, B, C, D ou E")
    ap.add_argument("--name", required=True)
    ap.add_argument("--control", required=True, help="fichier de contrôle JSON")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--n-rounds", type=int, default=None)
    ap.add_argument("--blockchain", action="store_true")
    ap.add_argument("--mode", choices=["batch", "per_client"], default=None)
    ap.add_argument("--ipfs", action="store_true")
    args = ap.parse_args()

    scenario = Path("experiments/configs") / f"scenario_{args.scenario}.yaml"
    if not scenario.exists():
        raise SystemExit(f"Scénario introuvable : {scenario}")
    overrides = {
        "control_file": str(Path(args.control).resolve()),
        "blockchain": {"enabled": args.blockchain},
        "ipfs": {"enabled": args.ipfs},
    }
    if args.mode:
        overrides["blockchain"]["mode"] = args.mode
    if args.seed is not None:
        overrides["seed"] = args.seed
    if args.n_rounds is not None:
        overrides["fl"] = {"n_rounds": args.n_rounds}
    cfg = load_config(str(scenario), overrides=overrides)
    run_experiment(cfg, scenario_name=args.name)


if __name__ == "__main__":
    main()
