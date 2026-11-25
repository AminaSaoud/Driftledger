import numpy as np
import pytest
from flwr.common import ndarrays_to_parameters

from src.chain.hashing import (
    client_pseudonym, hash_parameters, hash_weights, load_model_file, to_bytes32,
)
from src.metrics.logger import RunLogger


def _weights(seed=0):
    rng = np.random.default_rng(seed)
    return [rng.normal(size=(4, 3)).astype(np.float32),
            rng.normal(size=(3,)).astype(np.float32)]


def test_same_weights_same_hash():
    assert hash_weights(_weights()) == hash_weights(_weights())
    h = hash_weights(_weights())
    assert h.startswith("0x") and len(h) == 66


def test_one_changed_weight_changes_hash():
    w = _weights()
    w2 = [a.copy() for a in w]
    # plus petit écart représentable en float32
    w2[0][0, 0] = np.nextafter(w2[0][0, 0], np.float32(np.inf))
    assert hash_weights(w) != hash_weights(w2)


def test_shape_is_part_of_the_hash():
    a = np.arange(6, dtype=np.float32)
    assert hash_weights([a.reshape(2, 3)]) != hash_weights([a.reshape(3, 2)])
    assert hash_weights([a]) != hash_weights([a[:3], a[3:]])


def test_dtype_and_memory_layout_do_not_matter():
    w = _weights()
    as_f64 = [a.astype(np.float64) for a in w]
    fortran = [np.asfortranarray(a) for a in w]
    assert hash_weights(w) == hash_weights(as_f64) == hash_weights(fortran)


def test_flower_parameters_give_the_same_hash():
    w = _weights()
    assert hash_parameters(ndarrays_to_parameters(w)) == hash_weights(w)


def test_saved_model_reloads_with_same_hash(tmp_path):
    w = _weights()
    path = RunLogger(tmp_path).save_model("round_001_global", w)
    assert hash_weights(load_model_file(path)) == hash_weights(w)


def test_pseudonym_is_stable_and_salted():
    assert client_pseudonym(0, "s") == client_pseudonym(0, "s")
    assert client_pseudonym(0, "s") != client_pseudonym(1, "s")
    assert client_pseudonym(0, "s") != client_pseudonym(0, "autre")
    assert len(to_bytes32(client_pseudonym(3, "s"))) == 32


def test_to_bytes32_rejects_wrong_length():
    with pytest.raises(ValueError):
        to_bytes32("0x1234")
