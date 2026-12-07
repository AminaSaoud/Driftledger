# Security

DriftLedger is a research prototype. **Do not expose it to a public network or use real sensitive data.**

## Reporting a vulnerability

Do not open a public issue. Use GitHub private vulnerability reporting (*Security* tab) if enabled, or contact the maintainers directly.

## Secrets

Keys generated in `blockchain/besu/network/` and `blockchain/besu/.env` are ignored by Git. Never use these MetaMask accounts with real funds. If a key is published, regenerate the network with `--force`.

## Known limitations

- Besu RPC ports (8545 to 8548) are published on all host interfaces, with `host-allowlist=*` and open CORS.
- All client keys are on the same machine in simulation.
- `client_salt` is committed, so client pseudonyms are easy to recover.
- Ledger routes (`/api/ledger`, `/api/trace`) are readable by any authenticated user, including organisations.
- Detector state is stored with `pickle`: do not load a `runs/` directory from an unknown source.
- The JWT uses an in-house implementation that should be audited or replaced before real use.
