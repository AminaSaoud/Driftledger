# Architecture

## Data pipeline

1. Cleaning (`src/data/loader.py`): age in years, outlier filtering, BMI computation.
2. Stratified split into training and global test sets. Clients never see the test set.
3. Normalisation using statistics from the global training set (a simulation simplification).
4. `iid` or `dirichlet` partitioning, with a local validation set per client.
5. Flower simulation with an MLP (hidden layers 64 and 32 by default).

## Anatomy of a round

```mermaid
sequenceDiagram
    participant S as Server
    participant C as Client K
    participant B as DriftLedger contract
    S->>C: global model
    C->>C: pre-training evaluation + ADWIN
    C->>C: local training
    C->>S: weights, metrics, hash, signature
    S->>S: policy, coordinator, integrity, quorum
    S->>S: FedAvg aggregation
    S->>B: updates and global model hash
```

Signing and on-chain writes happen only when the blockchain is enabled.

## Drift

Drift is injected into both the training **and** validation data of the targeted clients from `drift.round` onward. The detector only sees the sequence of errors (0 or 1) and only reacts to error increases, after the warm-up period.

## Reaction policy

A flagged client stays flagged until it recovers. Severity is:

```
delta_e = (1 - acc_before) - e_ref
```

`e_ref` is the mean error over the last healthy rounds, frozen at flag time.

| Mode | Effect |
|---|---|
| `keep` | aggregated normally |
| `exclude` | removed from FedAvg |
| `downweight` | weight multiplied by `max(min_factor, 1 - severity_slope * delta_e)` |

Decision order: policy, then coordinator, then integrity check. An exclusion for an invalid hash or signature cannot be overridden.

## Audit trail

- **Hash:** SHA-256 over a fixed serialisation of the weights (`DLv1`, float32 little-endian).
- **Identity:** each client signs `(chainId, contract, round, clientId, modelHash)`.
- **Contract:** one deployment per run, writes restricted to the server. An invalid signature is recorded as such.
- **Modes:** `batch` (one transaction per round) or `per_client`.
- **IPFS:** the CID identifies the file; weight integrity relies on the on-chain SHA-256.

## Observed overhead

Measurements reported by the team (scenario E, 30 rounds, 4 clients, 1 s blocks, stream, IPFS and signatures enabled), on a single machine:

| Mode | Gas per round | Chain time per round |
|---|---|---|
| `batch` | ≈ 420,000 | ≈ 540 ms |
| `per_client` | ≈ 530,000 | ≈ 600 ms |

IPFS adds about 180 ms per round, compared with about 0.5 s of learning.

## Portal

The API reads the CSV files in `runs/` on demand. SQLite (`portal_data/portal.sqlite`) stores human actions: alerts, comments, statuses and the audit log. The coordinator controls a live run through a JSON control file re-read at each round. Finished runs and runs started with `run_single.py` are read-only.
