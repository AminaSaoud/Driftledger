# DriftLedger

**Auditable federated learning: drift detection and traceability on a private blockchain.**

DriftLedger is a research project that trains a classification model across several organisations without pooling their data. It detects drift at each participant, adapts aggregation, and can record every model update on a private Hyperledger Besu network.

> **Status:** research prototype, simulated on a single machine. Not intended for production or clinical use.

## Authors

- Zakaria Rebbah
- Amina Saoud
- Souhaib Sellab

**Supervisor:** Prof. Mohamed Hanine

## Features

- **Federated learning** with Flower and PyTorch (MLP, FedAvg), IID or Dirichlet partitioning.
- **Controlled drift injection:** `label_flip`, `feature_shift`, `noise`, sudden or gradual.
- **Detection** with ADWIN on each client's error stream.
- **Server reaction policy:** `keep`, `exclude` or `downweight`.
- **Audit trail:** SHA-256 model hashes, client signatures (EIP-191), smart contract, optional IPFS storage.
- **Web portal** for three roles (organisation, coordinator, auditor) with MetaMask login. The interface is in French.

## Architecture

```mermaid
flowchart LR
    subgraph Clients["Organisations (FL clients)"]
        C["Local training<br/>+ ADWIN detector"]
    end
    C -- "weights, metrics,<br/>hash, signature" --> S["FL server<br/>drift policy + FedAvg"]
    S -- "global model" --> C
    S -- "hashes and decisions" --> B[("Besu QBFT<br/>DriftLedger.sol")]
    S -. ".npz files" .-> I[("IPFS")]
    S -- "CSV and models" --> R[("runs/")]
    R --> A["FastAPI"]
    B --> A
    I -.-> A
    A <--> W["React portal"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

| Area | Technologies |
|---|---|
| Learning | Python, Flower, PyTorch, scikit-learn, River |
| Blockchain | Hyperledger Besu (QBFT, 4 validators), Solidity 0.8.24, web3.py |
| Storage | CSV, SQLite, IPFS (Kubo) |
| API | FastAPI, Uvicorn |
| Frontend | React, TypeScript, Vite, Tailwind CSS, Recharts |

## Quick start

Requirement: Python (3.12 recommended). Run all commands **from the repository root**.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS (see docs/INSTALLATION.md)
pip install -r requirements.txt

python experiments/run_single.py --scenario E
```

The [Cardiovascular Disease](https://www.kaggle.com/datasets/sulianova/cardiovascular-disease-dataset) dataset is downloaded automatically on first run. Results are written to `runs/E_adwin_seed0/`.

Blockchain and IPFS are disabled by default. For the full setup (Docker and web portal), see [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Experimental scenarios

| Scenario | Drift | Detection | Reaction |
|---|---|---|---|
| A | no | yes (passive) | `keep` (default) |
| B | yes | no | none |
| C | yes | yes | `keep` |
| D | yes | yes | `exclude` |
| E | yes | yes | `downweight` |

## Repository structure

```
api/           FastAPI backend of the portal
blockchain/    Solidity contract, compiled artifact, Besu network
experiments/   Launch scripts and YAML scenarios
src/           Data, drift, federated learning, chain, metrics
tests/         pytest tests
web/           React portal
config.yaml    Central configuration
```

## Documentation

- [Installation and usage](docs/INSTALLATION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Experiments and configuration](docs/EXPERIMENTS.md)
- [API reference](docs/API.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)

## Known limitations

- Only the ADWIN detector is implemented (`page_hinkley` and `threshold` raise an error).
- `experiments/run_all.py`, `src/drift/drift_metrics.py` and `src/metrics/analysis.py` are still empty.
- Remote agents, automation and prediction features of the portal are not built.
- Model "deployment" by an organisation is only recorded in the portal.
- Data chunking (`data.stream`) has not been calibrated on the full dataset.
- In simulation, all keys and nodes live on the same host.
