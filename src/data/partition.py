"""Répartition des données entre les clients et split train/validation local."""
import numpy as np


def split_iid(y, n_clients, seed):
    """Tirage aléatoire : chaque client reçoit une part égale."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(y))
    return [part.tolist() for part in np.array_split(idx, n_clients)]


def split_dirichlet(y, n_clients, alpha, seed, min_size=500):
    """Non-IID : les proportions de chaque classe varient selon le client.

    Plus alpha est petit, plus les clients sont différents.
    On recommence jusqu'à ce que chaque client ait au moins min_size exemples.
    """
    rng = np.random.default_rng(seed)
    classes = np.unique(y)

    for _ in range(100):
        client_idx = [[] for _ in range(n_clients)]
        for c in classes:
            idx_c = np.where(y == c)[0]
            rng.shuffle(idx_c)
            props = rng.dirichlet([alpha] * n_clients)
            cuts = (np.cumsum(props) * len(idx_c)).astype(int)[:-1]
            for k, part in enumerate(np.split(idx_c, cuts)):
                client_idx[k].extend(part.tolist())
        if min(len(ci) for ci in client_idx) >= min_size:
            return client_idx

    raise RuntimeError("Impossible d'obtenir des clients assez grands : augmente alpha.")


def split_local(indices, val_size, seed):
    """Sépare les indices d'un client en train / validation."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(indices)
    n_val = int(len(idx) * val_size)
    return idx[n_val:], idx[:n_val]


def partition_data(X, y, cfg):
    """
    Retourne une liste (une entrée par client) de dictionnaires :
      X_train, y_train, X_val, y_val
    """
    n = cfg.data.n_clients
    if cfg.data.partition == "iid":
        parts = split_iid(y, n, cfg.seed)
    elif cfg.data.partition == "dirichlet":
        parts = split_dirichlet(y, n, cfg.data.dirichlet_alpha, cfg.seed)
    else:
        raise ValueError(f"Partition inconnue : {cfg.data.partition}")

    clients = []
    for k, idx in enumerate(parts):
        tr, va = split_local(idx, cfg.data.local_val_size, cfg.seed + k)
        clients.append({
            "X_train": X[tr], "y_train": y[tr],
            "X_val": X[va], "y_val": y[va],
        })
    return clients