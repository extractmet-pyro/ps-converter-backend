# Validation report

Generated 23 December 2026. All results are synthetic. **None of them demonstrates plant accuracy.**

## 1. Commands run for this release

| Check | Environment | Result |
|---|---|---|
| `pip install -r requirements-dev.txt -c constraints.txt` from the unpacked ZIP | Linux, new Python 3.12.3 environment | installed |
| `pytest -q` | same | 108 passed |
| `scripts/smoke_test.py` | same, SQLite | all checks passed; full batch 416 min, 164.1 t blister; MPC solve 1.5 s |
| `scripts/smoke_test.py` | same, PostgreSQL 16 | all checks passed |
| `npm ci`, `npm audit` | unpacked ZIP, Node 22 | installed; 0 known vulnerabilities |
| `npm test` | same | 17 passed |
| `npm run build` | same | built |
| `npm run test:e2e` | built site in Chrome with software 3D rendering, against the clean backend | 9 passed |
| Screen review | models screen in this release; all 22 screens (dark) and eight (light) in 1.0.0; the browser suite covers all 22 | no overflow or console errors |
| All 12 scenarios and 5 vessel presets | Linux | completed; the acid-plant-unavailable case blocks the blow by design |

### Not run

- Windows, by hand or in CI
- GitHub Actions and GitHub Pages workflows
- Render deployment. Settings were compared with Render's documentation only
- Docker image build. No Docker service was available
- OPC UA against a live server; any real historian
- Sign-in through a company identity provider
- Comparison with any plant batch

## 2. Default synthetic batch

Cycle 397 min, blister 179.3 t at 0.025 % S and 0.38 % O, skimmed slag 77.3 t, SO₂ 101.5 t.

| Element | In, kg | Out, kg | In vessel, kg | Residual, kg | Residual, % |
|---|---:|---:|---:|---:|---:|
| Cu | 184,937.3 | 182,074.4 | 2,862.9 | -3.3e-09 | -1.8e-12 |
| Fe | 44,233.7 | 41,273.8 | 2,959.9 | -1.3e-10 | -3.0e-13 |
| S | 51,817.8 | 51,817.0 | 0.9 | -1.3e-09 | -2.5e-12 |
| O | 86,989.9 | 85,516.5 | 1,473.3 | -4.1e-09 | -4.7e-12 |
| Si | 9,422.1 | 9,176.2 | 245.9 | 5.9e-11 | 6.2e-13 |
| Ca | 206.3 | 201.6 | 4.8 | -4.8e-13 | -2.3e-13 |
| Mg | 167.1 | 105.2 | 61.9 | -3.5e-13 | -2.1e-13 |
| Al | 356.5 | 348.3 | 8.2 | -2.0e-12 | -5.6e-13 |
| N | 191,284.9 | 191,284.9 | 0.0 | 0.0e+00 | 0.0e+00 |
| H | 301.1 | 301.1 | 0.0 | 3.3e-11 | 1.1e-11 |
| Ar | 3,640.2 | 3,640.2 | 0.0 | 0.0e+00 | 0.0e+00 |

Energy residual 6.5e-10 MJ, 1.4e-13 % of 463.8 GJ reaction heat. The very small residuals mean the bookkeeping is exact. They say nothing about whether the kinetics are right.

This is the nominal model. The desk and the benchmark run the same recipe on a simulated plant with hidden offsets, so their standard batch reads about 416 min and 164 t of blister.

## 3. Estimator and learned model

60 synthetic batches, whole-batch chronological split 36/12/12. Held-out error in ln(uptake): RMSE 0.025, bias 0.006, against 0.229 with no correction. The nominal 80 % interval covered 77 % (copper blow 77 %, slag blow 77 %). The interval is slightly too narrow, which is a known defect; the campaign drifts on purpose.

Endpoint time error at 280 decision points on held-out batches, counting only blows that reached their target:

| Method | Slag blow MAE, min | Copper blow MAE, min | All, MAE | All, bias | Within-10-min precision / recall |
|---|---:|---:|---:|---:|---:|
| Physics only | 1.3 | 12.0 | 9.3 | -9.2 | 0.93 / 1.00 |
| ML only | 4.0 | 4.8 | 4.6 | 0.8 | 0.95 / 0.80 |
| Physics + learned uptake | 1.2 | 4.0 | 3.3 | -3.2 | 1.00 / 1.00 |
| Physics + estimator | 1.0 | 4.0 | 3.2 | -2.9 | 1.00 / 1.00 |

The ML-only column has no conservation and no extrapolation safeguard, so it is a baseline and not a candidate. Element balances with the hybrid active closed to 1e-11 %. The correction was active at 92 % of decision points and fell back to physics at the rest.

## 4. Calibration self-test

| Parameter | Start | Fitted | sd | True | Error / sd |
|---|---:|---:|---:|---:|---:|
| ntu_ref | 3.3 | 2.256 | 0.029 | 2.3 | -1.5 |
| w_feo | 0.065 | 0.07139 | 0.011 | 0.08 | -0.8 |
| loss_mult | 1 | 1.075 | 0.26 | 1.25 | -0.7 |
| k_flux | 0.007 | 0.005767 | 0.00088 | 0.0055 | 0.3 |

106 noisy observations; weighted residual RMS 2.85 → 0.89; condition number 21. Heat loss is the least certain parameter because two slag blows constrain it weakly.

## 5. Closed-loop MPC comparison

Same recipe, seed and hidden plant for each controller. The controller sees only the estimator.

| Case | Controller | T deviation, K rms | T range, °C | Min outside limits | Blow, min | Cu to slag, kg/t | O₂, Nm³/t | Blister, t | Solve p50 / p95, s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| nominal plant | Fixed policy | 28.8 | 1,187–1,307 | 25 | 331 | 13.1 | 311 | 164.1 | – |
| nominal plant | MPC, nominal model | 12.1 | 1,192–1,271 | 0 | 395 | 8.3 | 265 | 188.5 | 1.9 / 4.3 |
| nominal plant | MPC with estimator | 10.1 | 1,192–1,269 | 0 | 406 | 8.5 | 271 | 184.3 | 1.6 / 3.4 |
| hot: low loss, +2 % O2 | Fixed policy | 65.3 | 1,195–1,376 | 132 | 298 | 10.1 | 271 | 184.1 | – |
| hot: low loss, +2 % O2 | MPC, nominal model | 22.2 | 1,198–1,325 | 26 | 410 | 8.3 | 259 | 193.9 | 1.5 / 3.1 |
| hot: low loss, +2 % O2 | MPC with estimator | 22.8 | 1,198–1,323 | 24 | 369 | 8.7 | 275 | 184.1 | 1.5 / 3.6 |
| restricted tuyeres, high loss | Fixed policy | 41.6 | 1,137–1,267 | 44 | 354 | 16.0 | 386 | 141.2 | – |
| restricted tuyeres, high loss | MPC, nominal model | 18.9 | 1,185–1,249 | 0 | 386 | 9.3 | 317 | 170.3 | 2.2 / 4.6 |
| restricted tuyeres, high loss | MPC with estimator | 9.3 | 1,185–1,250 | 0 | 400 | 9.7 | 335 | 156.2 | 1.6 / 4.5 |

Solver outcomes over 597 solves: optimal 593, infeasible predicted 2, infeasible now 2. When no move was actionable the benchmark kept the previous simulated settings so the run could finish; the desk itself offers nothing in that case.

Read this table as a check that the controller works and what it trades. It is not evidence of plant savings.

## 6. Known defects and missing data

- Oxygen uptake intervals cover 77 % of held-out points against a nominal 80 %.
- Endpoint time in the copper blow is biased early by about 4 min with the estimator and about 12 min with physics alone, on synthetic batches.
- The hot-plant benchmark still spends about 25 min outside temperature limits early in the copper blow, while coolant ramps up from zero.
- The advice weights favour temperature. In the benchmark blowing took 47 to 75 min longer than the fixed policy.
- Cold charge is modelled as clean and cold. The published plant cycle can only close its heat balance if the cold charge is warm or reactive.
- The default batch has less magnetite in the first skim, less copper in the last skim and less SO₂ in the slag blow than the published ranges.
- Most sources in the literature check were read as abstracts or extracts.
- Slag activity, liquidus, viscosity and magnetite solubility are reduced-order surrogates, not database calculations. Oxidic copper in slag is low during the slag blow and needs calibration.
- Residual slag in the copper blow reaches very high magnetite contents because no late flux is added in the default recipe.
- Thermochemical data for Cu₂S, solid oxides and dissolved S and O need checking against primary compilations before plant use.
- Trace elements (Pb, Zn, As, Sb, Bi, Ni, precious metals) are reported as unavailable, not estimated.
- R7 magnetite reduction is integrated forward only.
- Live batches are held by one process; run one worker.

## 7. Acceptance matrix

| Group | Evidence required | Where | Status |
|---|---|---|---|
| Stoichiometry | A·N = 0; FeS and Cu₂S fixtures; shared oxygen; no phantom copper | `tests/unit/test_stoichiometry.py` | pass |
| Element balance | ≤ 1e-6 relative in unit tests, ≤ 0.1 % over a batch | `test_full_batch_ledgers, test_property_conservation_and_positivity` | pass |
| Energy balance | Adiabatic fixture; ≤ 0.5 %; no double reaction heat | `tests/unit/test_energy_geometry.py` | pass |
| Numerical stability | No negative inventory or NaN; < 1 % on halved step | `test_convergence.py, property tests` | pass |
| Batch events | Multiple charges, skims, interruption, heel, duplicates, illegal moves, restart | `tests/integration/test_batch.py` | pass |
| Metallurgical behaviour | Fe first, Cu enrichment, SO₂, S removal, oxide under overblow | `test_metallurgical_tendencies, test_overblow_raises_oxide` | pass |
| Thermal and gas | Cooling, coolant demand, feed temperature, capture, analyser lag | `test_energy_geometry.py, test_analyser_lags_true_gas` | pass |
| Estimation | Noise, gaps, late samples, PSD covariance, booked corrections, advice off | `tests/integration/test_estimation_ml.py` | pass |
| ML | Batch split, causality, OOD fallback, hash, bounds | `tests/integration/test_estimation_ml.py` | pass |
| MPC | Feasible, ramps, infeasible, timeout, gates, model match | `tests/integration/test_mpc.py` | pass |
| API and storage | Schemas, isolation, CORS, WebSocket, concurrency, recovery, export | `tests/contract/test_api.py` | pass |
| GUI | Run, manual, custom vessel, advice, 3D, fallback, offline, roles, tablet | `frontend tests/e2e/desk.spec.js` | pass |
| Reproducibility | Clean install from the ZIPs, pinned versions, fixed seed | `section 1` | pass |
