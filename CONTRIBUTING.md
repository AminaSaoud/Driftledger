# Contributing

## Workflow

1. Create a branch from the main branch: `feat/…`, `fix/…`, `docs/…`.
2. Keep commits small, preferably following [Conventional Commits](https://www.conventionalcommits.org/).
3. Run `python -m pytest` and, if `web/` changed, `npm --prefix web run build`.
4. Open a pull request describing the change, the tests run and any skipped tests.

## Conventions

- Code comments, docstrings and log messages are in French; repository documentation is in English.
- Read hyperparameters from configuration; never hardcode them.
- Enforce role filtering in the API, not only in React.
- Preserve reproducibility (seeds, aggregation order).
- A new client metric must also be forwarded in `src/fl/strategy.py`.
- After changing the contract, recompile and commit `blockchain/build/DriftLedger.json`.
- Never commit keys, `.env` files, data or `runs/` directories.
