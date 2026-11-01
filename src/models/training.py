"""Entraînement, évaluation et conversion des poids."""
from collections import OrderedDict

import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, TensorDataset

DEVICE = torch.device("cpu")   # CPU suffisant pour ce MLP, et plus déterministe


def get_weights(model: nn.Module) -> list:
    """Poids du modèle -> liste de tableaux numpy float32 (ordre fixe)."""
    return [v.detach().cpu().numpy().astype(np.float32) for v in model.state_dict().values()]


def set_weights(model: nn.Module, weights: list) -> None:
    """Charge une liste de tableaux numpy dans le modèle."""
    keys = model.state_dict().keys()
    state = OrderedDict({k: torch.tensor(w) for k, w in zip(keys, weights)})
    model.load_state_dict(state, strict=True)


def train_local(model, X, y, epochs, lr, batch_size, seed=0) -> float:
    """Entraîne le modèle. Retourne la perte moyenne de la dernière epoch."""
    model.to(DEVICE).train()
    ds = TensorDataset(torch.from_numpy(X), torch.from_numpy(y))
    g = torch.Generator().manual_seed(seed)
    loader = DataLoader(ds, batch_size=batch_size, shuffle=True, generator=g)

    opt = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = nn.CrossEntropyLoss()

    last_loss = 0.0
    for _ in range(epochs):
        total, n = 0.0, 0
        for xb, yb in loader:
            opt.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
            total += loss.item() * len(xb)
            n += len(xb)
        last_loss = total / max(n, 1)
    return last_loss


@torch.no_grad()
def evaluate(model, X, y) -> dict:
    """Retourne accuracy, f1 (macro), loss et errors (liste 0/1 : 1 = erreur)."""
    model.to(DEVICE).eval()
    logits = model(torch.from_numpy(X))
    loss = nn.CrossEntropyLoss()(logits, torch.from_numpy(y)).item()
    preds = logits.argmax(dim=1).numpy()
    errors = (preds != y).astype(int)
    return {
        "accuracy": float(1.0 - errors.mean()),
        "f1": float(f1_score(y, preds, average="macro", zero_division=0)),
        "loss": float(loss),
        "errors": errors.tolist(),
    }