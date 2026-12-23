# ps-converter-backend

Physics, estimation, control advice and API for a Peirce–Smith copper converter digital twin.

> **Synthetic demonstration.** Parameters are illustrative and uncalibrated. No actuator output exists. Not for plant operation.

## Quick start

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt -c constraints.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn app.main:app --port 8000
```

On Windows use `py -3.12 -m venv .venv` and `.\.venv\Scripts\python.exe`. Then open `/docs`, or run `scripts/smoke_test.py`.

## What it does

* Three to many slag blows, skims, a copper blow, holds, interruptions, reblows, heel and tap as a hybrid batch model
* Eleven integrated reactions on one shared oxygen budget, with equilibrium limits from Gibbs energies
* Element and energy ledgers that close at every step
* Conduction, convection and radiation through a four-node lining; scaled vessel geometry with tilt
* Unscented Kalman filter with late-assay handling; endpoint time with a range
* Bounded learned correction to oxygen uptake, with out-of-distribution fallback
* Constrained receding-horizon MPC that explains itself and stays silent when it should
* REST and WebSocket API, roles, isolation, audit, PostgreSQL or SQLite, restart recovery
* Replay of historian CSV files and shadow ingest

## Layout

`app/physics` pure model · `app/estimation` · `app/ml` · `app/control` · `app/services` · `app/api` · `app/integrations` · `app/storage` · `config` · `data` · `scripts` · `tests` · `docs`

## Rebuild the model artifacts

```bash
python scripts/generate_synthetic.py --batches 60 --jobs 4
python scripts/train.py
python scripts/evaluate.py --jobs 4
python scripts/calibrate.py
python scripts/benchmark_mpc.py --jobs 4
python scripts/make_examples.py
```

## Documents

`docs/model_manual.md`, `docs/api.md`, `docs/operator_manual.md`, `docs/validation.md`, `docs/security.md`, `docs/commissioning.md`. Hosting: see the deployment guide delivered with this package.
