"""Chargement, nettoyage et normalisation du dataset Cardiovascular Disease."""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from src.data.download import download_dataset

NUMERIC_COLS = ["age", "height", "weight", "ap_hi", "ap_lo", "bmi"]


def load_raw(cfg) -> pd.DataFrame:
    """Lit le CSV (le télécharge si besoin)."""
    path = Path(cfg.data.path)
    if not path.exists():
        download_dataset()
    df = pd.read_csv(path, sep=cfg.data.separator)
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Nettoyage : id, âge en années, valeurs aberrantes, IMC."""
    df = df.copy()
    if "id" in df.columns:
        df = df.drop(columns=["id"])

    df["age"] = df["age"] / 365.25

    # tensions aberrantes (valeurs négatives, énormes, ou systolique < diastolique)
    df = df[(df["ap_hi"] >= 70) & (df["ap_hi"] <= 250)]
    df = df[(df["ap_lo"] >= 40) & (df["ap_lo"] <= 150)]
    df = df[df["ap_hi"] > df["ap_lo"]]

    # tailles et poids aberrants
    df = df[(df["height"] >= 120) & (df["height"] <= 220)]
    df = df[(df["weight"] >= 30) & (df["weight"] <= 200)]

    df["bmi"] = df["weight"] / (df["height"] / 100) ** 2
    return df.reset_index(drop=True)


def load_dataset(cfg):
    """
    Retourne un dictionnaire :
      X_train, y_train : données destinées aux clients (avant partition)
      X_test,  y_test  : test global, jamais vu par les clients
      feature_names, scaler_stats
    """
    df = clean(load_raw(cfg))

    if cfg.data.max_rows:
        df = df.sample(n=min(cfg.data.max_rows, len(df)), random_state=cfg.seed)

    y = df[cfg.data.target].values.astype(np.int64)
    X_df = df.drop(columns=[cfg.data.target])
    feature_names = list(X_df.columns)

    X_train_df, X_test_df, y_train, y_test = train_test_split(
        X_df, y,
        test_size=cfg.data.test_size,
        random_state=cfg.seed,
        stratify=y,
    )

    # normalisation : statistiques calculées sur le train uniquement
    mean = X_train_df[NUMERIC_COLS].mean()
    std = X_train_df[NUMERIC_COLS].std().replace(0, 1.0)

    def scale(d: pd.DataFrame) -> np.ndarray:
        d = d.copy()
        d[NUMERIC_COLS] = (d[NUMERIC_COLS] - mean) / std
        return d.values.astype(np.float32)

    return {
        "X_train": scale(X_train_df),
        "y_train": y_train,
        "X_test": scale(X_test_df),
        "y_test": y_test,
        "feature_names": feature_names,
        "scaler_stats": {"mean": mean.to_dict(), "std": std.to_dict()},
    }