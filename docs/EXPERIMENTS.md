# Experiments and configuration

## Configuration

`config.yaml` is the single source. A file in `experiments/configs/` overrides it, then command-line options apply.

| Key | Default | Purpose |
|---|---|---|
| `seed` | 0 | reproducibility |
| `data.n_clients` | 4 | number of organisations |
| `data.partition` | `iid` | `iid` or `dirichlet` |
| `data.stream.enabled` | `true` | one data chunk per round |
| `data.stream.chunk_size` | 500 | provisional |
| `fl.n_rounds` | 30 | rounds |
| `fl.local_epochs` | 2 | local epochs |
| `drift.round` | 10 | drift start |
| `drift.clients` | `[0, 1]` | affected clients |
| `drift.type` | `label_flip` | drift type |
| `detection.adwin_delta` | 0.002 | ADWIN sensitivity |
| `detection.warmup_rounds` | 5 | early alerts ignored |
| `strategy.quorum` | 1 | minimum retained updates |

## Running

```bash
python experiments/run_single.py --scenario E --seed 1
python experiments/run_single.py --scenario experiments/configs/scenario_D.yaml --name D
python experiments/stream_calibration.py --max-rows 2000 --n-rounds 3 --partition iid
```

The last command is a quick smoke test, not a convergence result.

## Outputs

Each run creates `runs/<scenario>_<detector>_seed<N>/` (`nodetect` without detection). Rerunning with the same name and seed reuses that directory.

| File | Content |
|---|---|
| `config_used.yaml` | effective configuration |
| `metrics_clients.csv` | metrics, detection and decisions per client and round |
| `metrics_global.csv` | global model metrics (`acc_new`, `f1_new` after drift) |
| `models/` | local and global `.npz` weights |
| `chain.json` | blockchain information for the run |
| `chain_overhead.csv` | gas and latency (blockchain enabled) |

## Comparison rules

- Do not directly compare runs with and without `data.stream`: FedAvg weighting differs.
- `drift_active` and `drift_alpha` are ground truth; organisation routes do not return them.
- For the blockchain overhead share, use `round_chain_s`, not the sum of `latency_s`.
- Repeat each scenario with several seeds before drawing conclusions.
