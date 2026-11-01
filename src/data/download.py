"""Télécharge le dataset Cardiovascular Disease et le place dans data_raw/."""
import shutil
from pathlib import Path

import kagglehub

DATASET = "sulianova/cardiovascular-disease-dataset"
TARGET = Path("data_raw/cardio_train.csv")


def download_dataset(force: bool = False) -> Path:
    """Retourne le chemin du CSV local, en le téléchargeant si nécessaire."""
    if TARGET.exists() and not force:
        print(f"Dataset déjà présent : {TARGET}")
        return TARGET

    cache_dir = Path(kagglehub.dataset_download(DATASET))
    print("Téléchargé dans le cache :", cache_dir)

    csv_files = list(cache_dir.rglob("*.csv"))
    if not csv_files:
        raise FileNotFoundError(f"Aucun CSV trouvé dans {cache_dir}")

    # on prend le fichier cardio_train.csv s'il existe, sinon le premier CSV
    source = next((f for f in csv_files if f.name == "cardio_train.csv"), csv_files[0])

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(source, TARGET)
    print(f"Copié vers : {TARGET}")
    return TARGET


if __name__ == "__main__":
    download_dataset()