import numpy as np
import pytest

from src.data.stream import build_stream_slice, round_indices


def _slice(round_id, n_samples=500, n_rounds=5, **kwargs):
    kwargs.setdefault("chunk_size", 100)
    kwargs.setdefault("seed", 0)
    kwargs.setdefault("client_id", 0)
    return build_stream_slice(n_samples, round_id, n_rounds, **kwargs)


def test_same_seed_gives_same_indices():
    a = _slice(3)
    b = _slice(3)
    np.testing.assert_array_equal(a.indices, b.indices)
    assert a.pass_id == b.pass_id
    assert a.slot == b.slot
    assert a.chunk_size == b.chunk_size


def test_different_clients_get_different_order():
    a = _slice(1, client_id=0)
    b = _slice(1, client_id=1)
    assert not np.array_equal(a.indices, b.indices)


def test_slices_are_disjoint_and_cover_a_pass():
    slices = [_slice(r) for r in range(1, 6)]
    flat = np.concatenate([s.indices for s in slices])
    assert len(flat) == 500
    assert len(np.unique(flat)) == 500


def test_reshuffle_each_pass_changes_slices():
    first = _slice(1)
    second_pass = _slice(6)   # même slot, passe suivante
    assert second_pass.pass_id == 1
    assert second_pass.slot == first.slot
    assert not np.array_equal(first.indices, second_pass.indices)


def test_without_reshuffle_slices_repeat_each_pass():
    first = _slice(1, reshuffle_each_pass=False)
    second_pass = _slice(6, reshuffle_each_pass=False)
    np.testing.assert_array_equal(first.indices, second_pass.indices)


def test_sequential_order_is_contiguous():
    slices = [
        round_indices(10, r, 4, chunk_size=3, order="sequential", seed=0)
        for r in range(1, 5)
    ]
    flat = np.concatenate(slices)
    np.testing.assert_array_equal(flat, np.arange(10))
    for part in slices:
        assert np.all(np.diff(part) == 1)


def test_small_client_falls_back_to_full_data_each_round():
    # n < min_chunk_size : une seule tranche, donc tout le jeu à chaque round.
    for r in range(1, 6):
        sl = build_stream_slice(
            50, r, 30, chunk_size=None, min_chunk_size=128, seed=0, client_id=0
        )
        assert sl.chunk_size == 50
        assert sl.chunks_per_pass == 1
        assert len(sl.indices) == 50
        assert len(np.unique(sl.indices)) == 50


def test_auto_chunk_size_and_balanced_chunks():
    sl = build_stream_slice(1000, 1, 10, chunk_size=None, min_chunk_size=50,
                            seed=0, client_id=0)
    assert sl.chunk_size == 100
    assert sl.chunks_per_pass == 10

    # min_chunk_size impose une borne basse.
    sl = build_stream_slice(1000, 1, 100, chunk_size=None, min_chunk_size=128,
                            seed=0, client_id=0)
    assert sl.chunk_size == 128
    assert sl.chunks_per_pass == 8


def test_partial_last_pass_frequency_imbalance_at_most_one():
    n = 400
    n_rounds = 30
    seen = np.concatenate([
        round_indices(n, r, n_rounds, chunk_size=None, min_chunk_size=128,
                      seed=0, client_id=0)
        for r in range(1, n_rounds + 1)
    ])
    counts = np.bincount(seen, minlength=n)
    assert counts.sum() == len(seen)
    assert counts.max() - counts.min() <= 1


def test_invalid_parameters():
    with pytest.raises(ValueError):
        build_stream_slice(0, 1, 10)
    with pytest.raises(ValueError):
        build_stream_slice(100, 0, 10)
    with pytest.raises(ValueError):
        build_stream_slice(100, 1, 0)
    with pytest.raises(ValueError):
        build_stream_slice(100, 1, 10, chunk_size=0)
    with pytest.raises(ValueError):
        build_stream_slice(100, 1, 10, min_chunk_size=0)
    with pytest.raises(ValueError):
        build_stream_slice(100, 1, 10, order="random")
