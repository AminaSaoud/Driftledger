import argparse
import sys
from pathlib import Path

# Ajoute la racine du projet au sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config
from src.fl.simulation import run_experiment

def main():
    parser = argparse.ArgumentParser(description="Lancer une simulation Flower.")
    parser.add_argument(
        "--scenario",
        type=str,
        default="experiments/configs/scenario_A.yaml",
        help="Chemin vers le fichier YAML du scénario (ou juste la lettre: A, B, C, D)",
    )
    parser.add_argument("--name", type=str, default=None, help="Nom du scénario")
    parser.add_argument("--seed", type=int, default=None, help="Graine aléatoire (override)")
    args = parser.parse_args()

    # Si l'utilisateur passe juste 'A', 'B', etc.
    scenario_path = Path(args.scenario)
    if not scenario_path.exists():
        candidate = Path("experiments/configs") / f"scenario_{args.scenario}.yaml"
        if candidate.exists():
            scenario_path = candidate
        else:
            raise FileNotFoundError(f"Scénario introuvable : {args.scenario} ou {candidate}")

    scenario_name = args.name or scenario_path.stem.replace("scenario_", "")
    overrides = {"seed": args.seed} if args.seed is not None else None

    cfg = load_config(str(scenario_path), overrides=overrides)
    run_experiment(cfg, scenario_name=scenario_name)

if __name__ == "__main__":
    main()