# Release notes

## 1.1.0, 2026-12-22

Parameters checked against published converter practice; see docs/literature_check.md in the backend.

* Slag-blow oxygen uptake raised to about 92 %. The copper blow has its own factor and stays near 85 %.
* No desulfurisation while the blast is off below about 1 atm SO2. Blister now taps near 0.025 % S.
* Matte droplets in slag exchange continuously with the bath, so they no longer return sulfur at the end.
* Melt emissivity, hood temperature, lining heat capacity, magnetite level and coolant start temperatures updated.
* The controller now offers recovery advice when the bath is already above its temperature limit. Release 1.0.0 stopped advising there.
* Accretion growth depends on enrichment.
* New: config/literature.yaml, scripts/benchmark_literature.py, scripts/make_literature.py.
* Campaign, learned model, evaluation, calibration and controller benchmark regenerated.

## 1.0.0, 2026-12-22

First release. Synthetic demonstration. See the validation report in the backend for results, checks not run and known defects.
