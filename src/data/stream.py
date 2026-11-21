"""Répartition des données d'un client entre les rounds par tranches mélangées.

Ce mécanisme n'est PAS un flux temporel : les tranches n'ont aucun ordre
chronologique et le round 20 n'est pas plus "récent" que le round 2. Il s'agit
uniquement de faire voir au client une partie différente de son jeu
d'entraînement à chaque round.

Le calcul est volontairement sans état : Flower peut recréer le client entre
deux rounds, donc la tranche est entièrement déterminée par
(seed, client_id, round_id, paramètres de découpage).

Dans une même passe, les tranches sont disjointes et couvrent toutes les
lignes. Pour les petits clients (n < chunk_size * n_rounds), plusieurs passes
sont effectuées : certaines lignes peuvent alors être vues une fois de plus que
d'autres. Ce déséquilibre est faible (écart au plus 1) et n'est pas corrigé.
Ces petits clients peuvent aussi surapprendre davantage que les gros : à garder
en tête pour interpréter les métriques par client. Si ``chunk_size >= n``, une
seule tranche couvre tout le jeu et le flux devient équivalent au comportement
statique.
"""
import math
from dataclasses import dataclass

import numpy as np

VALID_ORDERS = ("shuffled", "sequential")


@dataclass(frozen=True)
class StreamSlice:
    """Tranche d'entraînement d'un client pour un round donné."""

    indices: np.ndarray
    round_id: int
    pass_id: int
    slot: int
    chunk_size: int
    n_train: int
    chunks_per_pass: int
    passes_completed: int


def _validate(n_samples, round_id, n_rounds, chunk_size, min_chunk_size, order):
    if n_samples <= 0:
        raise ValueError("n_samples doit être strictement positif.")
    if round_id < 1:
        raise ValueError("round_id commence à 1.")
    if n_rounds < 1:
        raise ValueError("n_rounds doit être strictement positif.")
    if min_chunk_size <= 0:
        raise ValueError("min_chunk_size doit être strictement positif.")
    if chunk_size is not None and chunk_size <= 0:
        raise ValueError("chunk_size doit être strictement positif ou null.")
    if order not in VALID_ORDERS:
        raise ValueError(f"order inconnu : {order!r} (attendu : {VALID_ORDERS}).")


def build_stream_slice(
    n_samples,
    round_id,
    n_rounds,
    *,
    chunk_size=None,
    min_chunk_size=128,
    order="shuffled",
    reshuffle_each_pass=True,
    seed=0,
    client_id=0,
) -> StreamSlice:
    """Construit la tranche du client pour ``round_id`` (1-indexé).

    Si ``chunk_size`` est ``None``, la taille est automatique :
    ``max(min_chunk_size, ceil(n_samples / n_rounds))``. Ce mode automatique
    n'est pas validé empiriquement par défaut ; voir
    ``experiments/stream_calibration.py``.

    Les bornes sont réparties de façon équilibrée (tailles à un près) pour
    éviter une dernière tranche minuscule.
    """
    _validate(n_samples, round_id, n_rounds, chunk_size, min_chunk_size, order)
    n_samples = int(n_samples)
    n_rounds = int(n_rounds)

    if chunk_size is None:
        chunk_size = max(int(min_chunk_size), math.ceil(n_samples / n_rounds))
    chunk_size = min(int(chunk_size), n_samples)

    chunks_per_pass = max(1, math.ceil(n_samples / chunk_size))
    pass_id = (round_id - 1) // chunks_per_pass
    slot = (round_id - 1) % chunks_per_pass

    if order == "shuffled":
        # Nouvelle permutation à chaque passe : les tranches de la passe
        # suivante ne répètent pas exactement celles de la passe précédente.
        permutation_seed = pass_id if reshuffle_each_pass else 0
        rng = np.random.default_rng([int(seed), int(client_id), permutation_seed])
        order_idx = rng.permutation(n_samples)
    else:
        order_idx = np.arange(n_samples)

    start = slot * n_samples // chunks_per_pass
    end = (slot + 1) * n_samples // chunks_per_pass

    return StreamSlice(
        indices=order_idx[start:end],
        round_id=round_id,
        pass_id=pass_id,
        slot=slot,
        chunk_size=chunk_size,
        n_train=n_samples,
        chunks_per_pass=chunks_per_pass,
        passes_completed=pass_id,
    )


def round_indices(n_samples, round_id, n_rounds, **kwargs) -> np.ndarray:
    """Raccourci retournant uniquement les indices de la tranche."""
    return build_stream_slice(n_samples, round_id, n_rounds, **kwargs).indices
