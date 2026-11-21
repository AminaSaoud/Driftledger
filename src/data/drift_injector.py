"""Injection de dérive (drift) déterministe et reproductible."""
import numpy as np


def drift_alpha(drift_cfg, current_round: int) -> float:
    """Calcule l'intensité de transition alpha (entre 0.0 et 1.0)."""
    start_round = drift_cfg.round
    if current_round < start_round:
        return 0.0

    speed = getattr(drift_cfg, "speed", "sudden")
    if speed == "sudden":
        return 1.0
    elif speed == "gradual":
        duration = getattr(drift_cfg, "gradual_duration", 1)
        if duration <= 0:
            return 1.0
        step = current_round - start_round + 1
        return min(1.0, float(step / duration))
    else:
        raise ValueError(f"Vitesse de drift inconnue : {speed}")


def apply_drift(X, y, cfg, client_id: int, current_round: int, split: str, feature_names: list):
    """
    Applique le drift aux données X, y si le client et le round sont éligibles.
    Ne modifie jamais X ou y en place.
    Retourne (X_modifié, y_modifié, alpha).
    """
    d_cfg = getattr(cfg, "drift", None)
    if d_cfg is None or not getattr(d_cfg, "enabled", False):
        return X, y, 0.0

    target_clients = getattr(d_cfg, "clients", [])
    if client_id not in target_clients:
        return X, y, 0.0

    alpha = drift_alpha(d_cfg, current_round)
    if alpha <= 0.0:
        return X, y, 0.0

    salt = 1 if split == "train" else 2
    # Générateur stable dépendant du seed, du client et du split
    rng = np.random.default_rng([cfg.seed, client_id, salt])
    u = rng.random(len(y))
    affected_mask = u < (alpha * d_cfg.intensity)

    drift_type = d_cfg.type
    X_out = X.copy()
    y_out = y.copy()

    if drift_type == "label_flip":
        feature_idx = feature_names.index(d_cfg.flip_feature)
        subgroup = (X[:, feature_idx] > d_cfg.flip_threshold) & affected_mask
        y_out[subgroup] = 1 - y_out[subgroup]

    elif drift_type == "feature_shift":
        feature_indices = [feature_names.index(f) for f in d_cfg.features]
        X_out[affected_mask, :][:, feature_indices] += d_cfg.shift_magnitude
        # Correction pour l'indexation Numpy 2D
        for idx in feature_indices:
            X_out[affected_mask, idx] += d_cfg.shift_magnitude

    elif drift_type == "noise":
        feature_indices = [feature_names.index(f) for f in d_cfg.features]
        noise_rng = np.random.default_rng([cfg.seed, client_id, salt, current_round])
        n_affected = int(affected_mask.sum())
        if n_affected > 0:
            noise = noise_rng.normal(0.0, d_cfg.noise_std, size=(n_affected, len(feature_indices)))
            for j, f_idx in enumerate(feature_indices):
                X_out[affected_mask, f_idx] += noise[:, j]

    else:
        raise ValueError(f"Type de drift inconnu : {drift_type}")

    return X_out, y_out, alpha


def new_concept_test(X, y, cfg, feature_names: list):
    """
    Applique le nouveau concept à 100% sur le jeu de test serveur
    pour mesurer l'adaptation du modèle global au nouveau concept.
    """
    d_cfg = cfg.drift
    drift_type = d_cfg.type
    X_out = X.copy()
    y_out = y.copy()

    if drift_type == "label_flip":
        feature_idx = feature_names.index(d_cfg.flip_feature)
        subgroup = X[:, feature_idx] > d_cfg.flip_threshold
        y_out[subgroup] = 1 - y_out[subgroup]

    elif drift_type == "feature_shift":
        for f in d_cfg.features:
            f_idx = feature_names.index(f)
            X_out[:, f_idx] += d_cfg.shift_magnitude

    elif drift_type == "noise":
        rng = np.random.default_rng([cfg.seed, 9999])
        for f in d_cfg.features:
            f_idx = feature_names.index(f)
            X_out[:, f_idx] += rng.normal(0.0, d_cfg.noise_std, size=len(X))

    else:
        raise ValueError(f"Type de drift inconnu : {drift_type}")

    return X_out, y_out
