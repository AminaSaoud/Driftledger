"""Calibre la taille des tranches du flux de données (data.stream).

Lance le scénario A une fois sans flux (baseline statique), puis avec le flux
activé pour chunk_size dans [500, 1000, 2000, auto]. Toutes les variantes
utilisent la même seed. Écrit un tableau récapitulatif dans runs/.

Le script doit être lancé depuis la racine du dépôt (load_config y lit
config.yaml). Pour un essai rapide :

    python experiments/stream_calibration.py --max-rows 2000 --n-rounds 3 --partition iid

Une calibration complète (dataset entier, 30 rounds) est coûteuse ; elle doit
être lancée avant de choisir une taille de tranche par défaut.
"""
import argparse
import csv
import sys
from copy import deepcopy
from pathlib import Path

# Permet de lancer le script directement depuis la racine du dépôt.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config
from src.fl.simulation import run_experiment

SCENARIO = "experiments/configs/scenario_A.yaml"
CHUNK_SIZES = [500, 1000, 2000, None]   # None = taille automatique


def _read_global_metrics(run_dir):
    path = Path(run_dir) / "metrics_global.csv"
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [
        {
            "round": int(row["round"]),
            "accuracy": float(row["accuracy"]),
            "f1": float(row["f1"]),
        }
        for row in rows
    ]


def _rounds_to_threshold(rows, threshold):
    for row in rows:
        if row["accuracy"] >= threshold:
            return row["round"]
    return ""


def _make_config(base_overrides, stream):
    overrides = deepcopy(base_overrides)
    overrides.setdefault("data", {})["stream"] = stream
    return load_config(SCENARIO, overrides)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-rows", type=int, default=None,
                        help="limite le dataset (essai rapide)")
    parser.add_argument("--n-rounds", type=int, default=None,
                        help="nombre de rounds (défaut : config.yaml)")
    parser.add_argument("--partition", choices=["iid", "dirichlet"], default=None,
                        help="partition des clients (défaut : config.yaml)")
    parser.add_argument("--seed", type=int, default=None,
                        help="seed commune à toutes les variantes")
    parser.add_argument("--output", type=Path, default=None,
                        help="chemin du CSV récapitulatif")
    args = parser.parse_args()

    base_overrides = {}
    if args.max_rows is not None:
        base_overrides.setdefault("data", {})["max_rows"] = args.max_rows
    if args.n_rounds is not None:
        base_overrides.setdefault("fl", {})["n_rounds"] = args.n_rounds
    if args.partition is not None:
        base_overrides.setdefault("data", {})["partition"] = args.partition
    if args.seed is not None:
        base_overrides["seed"] = args.seed

    # 1) Baseline statique : le comportement historique, sans flux.
    static_cfg = _make_config(base_overrides, {"enabled": False})
    static_dir = run_experiment(static_cfg, "calib_static")
    static_rows = _read_global_metrics(static_dir)
    if not static_rows:
        raise RuntimeError(f"Aucune métrique globale dans {static_dir}")
    baseline = static_rows[-1]
    threshold = 0.95 * baseline["accuracy"]

    rows = [{
        "variant": "static",
        "chunk_size": "",
        "final_accuracy": baseline["accuracy"],
        "final_f1": baseline["f1"],
        "rounds_to_95pct_static": "",
        "baseline_accuracy": baseline["accuracy"],
        "baseline_f1": baseline["f1"],
        "n_rounds": static_cfg.fl.n_rounds,
        "seed": static_cfg.seed,
        "max_rows": static_cfg.data.max_rows,
        "run_dir": str(static_dir),
    }]

    # 2) Variantes avec flux, même seed.
    for chunk_size in CHUNK_SIZES:
        label = "auto" if chunk_size is None else str(chunk_size)
        cfg = _make_config(
            base_overrides,
            {"enabled": True, "chunk_size": chunk_size},
        )
        run_dir = run_experiment(cfg, f"calib_stream_{label}")
        metrics = _read_global_metrics(run_dir)
        if not metrics:
            raise RuntimeError(f"Aucune métrique globale dans {run_dir}")
        final = metrics[-1]
        rows.append({
            "variant": f"stream_{label}",
            "chunk_size": label,
            "final_accuracy": final["accuracy"],
            "final_f1": final["f1"],
            "rounds_to_95pct_static": _rounds_to_threshold(metrics, threshold),
            "baseline_accuracy": baseline["accuracy"],
            "baseline_f1": baseline["f1"],
            "n_rounds": cfg.fl.n_rounds,
            "seed": cfg.seed,
            "max_rows": cfg.data.max_rows,
            "run_dir": str(run_dir),
        })

    output = args.output or (Path(static_cfg.output_dir) / "stream_calibration.csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nRécapitulatif écrit dans {output}")
    for row in rows:
        print(
            f"{row['variant']:>18} | acc {row['final_accuracy']:.4f} "
            f"| f1 {row['final_f1']:.4f} "
            f"| rounds→95% {row['rounds_to_95pct_static']}"
        )


if __name__ == "__main__":
    main()
