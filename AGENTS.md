# AGENTS.md

DriftLedger: federated-learning research project (Flower + PyTorch) on the Kaggle
Cardiovascular Disease dataset, with drift injection/detection and a
blockchain audit trail on a private Hyperledger Besu network. Early-stage: many advertised modules are 0-byte placeholders.

## Commands (run from repo root)

- Install: `pip install -r requirements.txt` (full pinned freeze, including the
  whole Streamlit/web3/Flower stack — not a minimal dependency list).
- Use the project venv: `.venv/Scripts/python.exe` (the global Python lacks
  `river`, so detector tests fail to import there).
- Tests: `.venv/Scripts/python.exe -m pytest` (`pytest` is not on PATH).
- Single test: `python -m pytest tests/test_partition.py::test_iid_balanced`
- Centralized baseline: `python -m experiments.centralized_baseline`
- FL run: `python experiments/run_single.py --scenario experiments/configs/scenario_A.yaml --name A`
  (thin wrapper around `run_experiment`; `experiments/run_all.py` is still
  empty). Scenario name is only used for the run directory.
- Stream calibration: `python experiments/stream_calibration.py` (add
  `--max-rows 2000 --n-rounds 3 --partition iid` for a smoke run). Writes
  `runs/stream_calibration.csv` with final accuracy/F1 and rounds to 95% of the
  static baseline.
- Dataset: auto-downloaded by `src/data/download.py` (KaggleHub) to
  `data_raw/cardio_train.csv`; `data_raw/` and `runs/` are gitignored.
- Small `data.max_rows` breaks the Dirichlet partition: each client must keep
  at least 500 rows, otherwise `split_dirichlet` raises. Override
  `data.partition: iid` for small smoke runs or raise `max_rows`.
- No linter, formatter, or typecheck config — do not assume one.
- Blockchain = private Hyperledger Besu network, QBFT, 4 validators (one per
  organisation), official image `hyperledger/besu:26.11.2`. No Hardhat, no
  Node.js in the project.
  1. `python blockchain/besu/setup_network.py` (once; `--force` regenerates
     keys and resets the chain, `--block-period N` sets seconds per block,
     default 1) writes `blockchain/besu/network/` (genesis + node keys),
     `network/clients/` (one key per FL client + public `addresses.json`) and
     `blockchain/besu/.env` (`BOOTNODE_ENODE`, `DRIFTLEDGER_PRIVATE_KEY`).
     All gitignored: they hold private keys. Rerunning without `--force` only
     creates missing client keys and does not reset the chain.
  2. `cd blockchain/besu; docker compose up -d` (RPC: node1 on 8545, node2-4
     on 8546-8548; IPFS Kubo API on 127.0.0.1:5001, gateway 127.0.0.1:8080).
     `docker compose down -v` wipes the chain AND the IPFS store.
- Contract compile: `python blockchain/compile.py` runs `ethereum/solc:0.8.24`
  in Docker (EVM `paris`, optimizer 200) and writes the VERSIONED
  `blockchain/build/DriftLedger.json` (ABI + bytecode + `sourceSha256`). Rerun
  it after editing the `.sol`; `tests/test_contract.py` fails if build/ is stale.
- Contract tests are Python (`tests/test_contract.py`), like the ledger
  integration tests; both use the `besu` / `new_ledger` fixtures in
  `tests/conftest.py` and are skipped when Besu is not reachable or the key is
  missing.
- Enable the chain for a run with `blockchain.enabled: true` (default false);
  client signatures with `blockchain.client_signatures: true` (default true,
  only active when the chain is on); IPFS with `ipfs.enabled: true` (default
  false, independent of the chain). `tests/test_ipfs.py` skips without Kubo.
- Besu 26.x quirks handled in our files: `operator generate-blockchain-config`
  writes everything then may still print "Output directory already exists"
  (setup checks the files, not the exit code); each node must advertise its
  own IP (`BESU_P2P_HOST`) or peers never connect; `--sync-min-peers=1`
  because the default 5 is never reached with 4 nodes.

## Config

- `config.yaml` is the single source; `load_config(scenario_path, overrides)`
  deep-merges scenario YAML then overrides and returns nested `SimpleNamespace`
  (`cfg.fl.n_rounds`). Always read hyperparameters from config, never hardcode.
- Scenarios in `experiments/configs/`: A = no drift (detection currently
  enabled, passive), B = drift only, C = drift + detection (`keep`),
  D = drift + detection (`exclude`), E = drift + detection (`downweight`).
- `load_config` resolves `config.yaml` relative to the cwd, so scripts must run
  from the repo root (this is also why `pytest.ini` sets `pythonpath = .`).
- `data.stream` spreads a client's local training data across rounds by shuffled
  chunks. It is disabled by default (`enabled: false`); with it off, the full
  local training set is used every round, exactly as before.
- It is NOT a temporal stream: chunks have no chronological order, and round 20
  is not "more recent" than round 2.
- `data.stream.chunk_size: 500` is provisional. `null` means auto
  (`max(min_chunk_size, ceil(n_train / fl.n_rounds))`), but auto has not been
  validated; run the calibration script before choosing a size. Within one pass
  chunks are disjoint. If `chunk_size >= n_train`, one chunk covers the whole
  local set and the stream is equivalent to static behavior. Small clients do
  several passes and can overfit more than large ones; the per-row frequency
  imbalance is at most one extra view.

## Architecture

- Pipeline: `loader.clean` → global stratified train/test split (test set never
  seen by clients) → `partition_data` (`iid` or `dirichlet`, per-client
  train/val) → Flower simulation with a small MLP.
- Flower client selection uses `context.node_config["partition-id"]`. Client data
  is cached per process in `_CACHE` in `src/fl/client.py`, keyed only by
  (seed, partition, alpha, n_clients) — changing other data settings in one
  process won't refresh it.
- Clients return `acc_before` / `acc_after` on their local validation set (the
  intended drift signal); `LoggedFedAvg` logs one CSV row per client/round and
  re-saves after every global evaluation. It whitelists client metric keys
  explicitly, so a new `FLClient` metric must also be forwarded in
  `src/fl/strategy.py` or it will not reach the CSV.
- With `data.stream.enabled`, `FLClient.fit` selects the current round's chunk
  via `src/data/stream.py` (stateless: deterministic from seed/client/round) and
  returns `num_examples = len(chunk)` instead of the total local size. This
  changes FedAvg weighting, so stream and non-stream runs are not directly
  comparable without noting it. Client metrics add `stream_pass`, `stream_slot`,
  `chunk_size`, `n_train`, and `passes_completed` (stream-off sentinels: -1 / -1
  / n_train / n_train / 0). `passes_completed` counts full passes completed
  before the current round (0 during the first pass).
- Reproducibility is deliberate: global `set_seed`, CPU-only training
  (`src/models/training.py`), fit results sorted by client id before aggregation,
  per-round/per-client training seeds.

## Drift (data-level concept drift)

- Injection lives in `src/data/drift_injector.py` (no Flower/torch import). A
  drift is a change of RULE for a subgroup, not random label noise. `label_flip`
  flips `y` only where the sample belongs to `drift.flip_feature >
  drift.flip_threshold`; severity is controlled by `flip_threshold` and
  `intensity`. Random flips would leave P(y|x) unchanged and teach nothing.
- Drift types: `label_flip` (subgroup rule change), `feature_shift` (adds
  `shift_magnitude` to the columns in `drift.features`), and `noise` (gaussian
  noise with `noise_std` on `drift.features`).
- Drift applies to BOTH the client's training arrays and its local validation
  arrays from `drift.round` onward. Before that round, validation is untouched.
  The pre-training `evaluate` (`acc_before`, `f1_before`, `errors`) uses the
  drifted validation, which is what a future detector needs.
- Per-sample sampling is stable: `u = default_rng([seed, client, salt])`
  (salt 1 = train, 2 = val) and a row is touched iff `u < alpha * intensity`.
  In `gradual` mode `alpha` grows with the round, so touched sets are nested and
  the drift does not flicker. `sudden` uses `alpha = 1` immediately.
- Drift is applied to the COMPLETE client array first, then the stream slice
  (`idx`) is extracted. Applying it after slicing would make `u` depend on the
  chunk.
- Client metrics add `drift_active` (int) and `drift_alpha` (float); these are
  the ground truth for future true/false positive scoring. They must be
  forwarded explicitly by `LoggedFedAvg.log_client` to reach
  `metrics_clients.csv`.
- When `drift.enabled` and `round >= drift.round`, the server also evaluates the
  global model on `new_concept_test(X_test, y_test, cfg, feature_names)` and
  logs `acc_new` / `f1_new` in `metrics_global.csv` (blank before the drift
  round). `LoggedFedAvg` therefore receives `feature_names` from
  `run_experiment`.
- Never mutate `self.data` / `_CACHE` in place: `apply_drift` returns copies
  when active and the same arrays when inactive.

## Server drift policy (`strategy.on_drift`)

- Pure logic in `src/fl/drift_policy.py` (`DriftPolicy`), state held by
  `LoggedFedAvg.policy` for the whole run. A client is flagged when its
  detector reports `drift_detected`, then stays flagged until it recovers.
- Severity is `delta_e = (1 - acc_before) - e_ref`, where `e_ref` is the mean
  error over the last `reference_window` unflagged rounds, frozen at flag
  time. NOT `err_after - err_before`: local training lowers the error exactly
  when drift happens, so that formula always gives factor 1.
- Recovery when `delta_e <= recovery_tolerance` (also right at the detection
  round if no degradation is measurable). Only unflagged rounds feed history.
- `keep`: flagged but aggregated normally. `exclude`: removed before FedAvg;
  if every client is removed, FedAvg returns None and Flower keeps the
  previous global model. `downweight`: `factor = max(min_factor, 1 -
  severity_slope * delta_e)`, `num_examples` replaced by `max(1,
  round(n * factor))` on a copy of `FitRes`.
- CSV columns: `decision` (kept/excluded/downweighted), `agg_weight`,
  `flagged`, `e_ref`, `delta_e` (blank when not flagged), `downweight_factor`.

## Model hashing and blockchain audit trail

- `src/chain/hashing.py`: SHA-256 over a fixed serialization (prefix `DLv1`,
  array count, ndim, shape, float32 little-endian C-order). dtype/layout of the
  input does not change the hash; shape does. Pseudonym =
  `sha256(f"{blockchain.client_salt}:{cid}")`. Both are `0x` + 64 hex (bytes32).
- Clients send `model_hash` in fit metrics. The server recomputes it from
  `fit_res.parameters`; a mismatch forces `decision="excluded"`
  (`hash_verified=0`). CSV adds `client_id`, `model_hash`, `hash_verified`;
  `metrics_global.csv` adds `global_model_hash`.
- Models are saved as `runs/<run>/models/round_XXX_client_K.npz` and
  `round_XXX_global.npz` (round 000 = initial model); reload with
  `load_model_file` to keep array order. The global model of round r is the one
  evaluated at round r (= aggregated at r, or unchanged if all were excluded).
- `src/chain/ledger.py`: `make_ledger(cfg)` returns `NullLedger` when disabled,
  else `Web3Ledger`, which DEPLOYS A NEW CONTRACT PER RUN from
  `blockchain.contract_info` (so rounds of different runs never collide). The
  server SIGNS LOCALLY with the key in env var `blockchain.private_key_env`
  (loaded from `blockchain.env_file` if unset); nodes hold no account. Nonce is
  tracked locally; gas price is 0 (zeroBaseFee + `--min-gas-price=0`); the
  node's chainId must equal `blockchain.chain_id` (1337). Run address goes to
  `runs/<run>/chain.json`. Only the server writes (from
  `LoggedFedAvg.aggregate_fit`), never Ray clients.
- `blockchain.mode`: `batch` = one `recordRound` tx per round, `per_client` =
  one `recordClientUpdate` per client + `commitRound`, all sent before waiting
  for receipts (usually same block). `chain_overhead.csv`: per tx `gas_used`,
  `latency_s` (send -> inclusion), `calldata_bytes`; per round `round_fl_s`
  (FL time since the previous chain write) and `round_chain_s` (wall time of
  the chain step). Use `round_chain_s`, NOT the sum of `latency_s`, for the
  overhead share: per_client txs are concurrent. Round 1 `round_fl_s` includes
  Ray start-up.
- Accuracy/F1 go on chain as basis points (uint16, x10000); decision codes are
  0 kept / 1 excluded / 2 downweighted.
- IPFS (`src/chain/ipfs.py`, `NullIPFS` when disabled): the server uploads and
  pins every saved `.npz` (CIDv1) and puts the CID on chain: per client in
  `ClientUpdate.ipfsCid`, per round in `RoundCommitted.globalModelCid` /
  `globalModelCidOf`. The CID identifies the FILE (zip metadata may differ for
  identical weights); weight integrity is the SHA-256 on chain. Global models
  for rounds >= 1 are saved/uploaded in `aggregate_fit` (also when all clients
  are excluded: the unchanged model), round 0 in `_evaluate_global`. CSV:
  `ipfs_cid` (clients), `global_model_cid` (global), `round_ipfs_s` (overhead).
- Client identity level 2 (`src/chain/identity.py`): client K signs
  `keccak256(abi.encode(chainId, contract, round, clientId, modelHash))` with
  EIP-191 using `client_keys_dir/client_K.key`. The server only reads
  `addresses.json`, registers them (`registerClients`, tx kind
  `register_clients`, round 0) and sends `contract_address`/`chain_id` in the
  fit config; without them the client does not sign. The server recovers the
  signer and EXCLUDES the update if it is not the registered address
  (`signature_valid=0`). On chain `recoverSigner`/`ecrecover` re-checks (low-s
  only); a bad signature does NOT revert, it is recorded as
  `signatureValid=false` (audit trail). The hash put on chain is the one the
  client signed (`committed_hash`); if the received weights differ, the update
  is excluded and the saved file fails `verifyLocal`.
- `client_keys_dir` is made absolute in `run_experiment` because Ray workers
  may not share the cwd.
- Measured on scenario E (30 rounds, 4 clients, Besu QBFT 1 s blocks, stream
  on, IPFS + signatures on): batch ≈ 420k gas and ≈ 540 ms chain time per
  round; per_client ≈ 530k gas and ≈ 600 ms; IPFS ≈ 180 ms per round (5
  uploads); FL ≈ 0.5 s per round. The chain cost is waiting for a block, not
  gas. Enabling chain/IPFS/signatures does not change FL results (identical
  CSV to the run without them). Without IPFS and signatures: ≈ 221k / 331k gas.

## Current gaps (do not infer behavior from filenames)

- 0-byte placeholders: `src/chain/verifier.py`,
  `src/drift/drift_metrics.py`, `src/metrics/analysis.py`, all of
  `dashboard/`, `experiments/run_all.py`, and `README.md`.
  `src/fl/simulation.py` is the only working orchestration.
- Only ADWIN is
  implemented in `src/drift/detectors.py` (`page_hinkley` / `threshold` raise).
- Full-dataset stream calibration has not been run yet. A 3-round smoke
  (`max_rows=2000`, `partition=iid`, `chunk_size=128`) confirmed that
  `stream_slot` changes per round (0, 1, 2) and that the new CSV columns are
  populated; it is not a convergence result. `chunk_size: 500` is provisional and
  auto (`null`) is unvalidated; run `experiments/stream_calibration.py` and
  record the result here before enabling the stream or changing the default.
- Signing keys live on one machine in simulation (all clients read the same
  `network/clients/` dir); in a real deployment each organisation keeps only
  its own `client_K.key`. Besu nodes still run on one host.

## Conventions

- Code comments, docstrings, log/print output, and docs are in French; keep
  French when editing existing files.
- Run artifacts (`metrics_clients.csv`, `metrics_global.csv`,
  `config_used.yaml`, `models/`) go under `runs/<scenario>_<detector>_seed<N>/`.
- Simulation resources are fixed at 1 CPU / 0 GPU per client; `num_supernodes`
  must equal `cfg.data.n_clients`.
