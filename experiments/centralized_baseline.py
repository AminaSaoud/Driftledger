"""Plafond de performance : entraînement centralisé, sans FL."""
from src.config import load_config
from src.data.loader import load_dataset
from src.models.mlp import MLP
from src.models.training import evaluate, train_local
from src.utils import set_seed


def main():
    cfg = load_config()
    set_seed(cfg.seed)
    d = load_dataset(cfg)

    model = MLP(d["X_train"].shape[1], cfg.model.hidden_sizes)
    for epoch in range(1, 21):
        loss = train_local(model, d["X_train"], d["y_train"], epochs=1,
                           lr=cfg.model.lr, batch_size=cfg.model.batch_size,
                           seed=cfg.seed + epoch)
        r = evaluate(model, d["X_test"], d["y_test"])
        print(f"epoch {epoch:2d} | loss {loss:.4f} | test acc {r['accuracy']:.4f} | f1 {r['f1']:.4f}")


if __name__ == "__main__":
    main()