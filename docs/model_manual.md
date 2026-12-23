# Model manual

Peirce–Smith converter digital twin, model `ps-core-1.1.0`. Every demonstration parameter is synthetic or illustrative. Nothing here has been fitted to a plant.

## 1. What is modelled

One horizontal, side-blown converter as a hybrid system: continuous integration inside a stage, discrete conservative events between and within stages.

| Control volume | State |
|---|---|
| Matte / white metal | kmol Cu₂S, FeS |
| Metallic copper | kmol Cu, dissolved S, dissolved O. Exists only when metal exists |
| Slag (one oxide-component basis) | kmol FeO, Fe₃O₄, SiO₂, CaO, MgO, Al₂O₃, Cu₂O |
| Entrained droplets in slag | kmol Cu₂S, FeS, Cu, separate from Cu₂O |
| Undissolved flux, unmelted coolant | kmol by compound, each with its own enthalpy pool |
| Lining | four thermal nodes, a wear proxy, an MgO account |
| Freeboard | quasi-steady, no hold-up |
| Gas analyser | transport delay plus first-order lag |

Out of scope: anode refining, vessel fluid dynamics, and As, Sb, Bi, Pb, Zn, Ni, Co, Ag, Au. Trace elements are reported as *unavailable* because no partition, volatilisation or dust data were supplied.

## 2. Material balance

For slot inventories **n**: dn/dt = F_in − F_out + N·r + J. The element matrix A satisfies A·N = 0 for each reaction (`tests/unit/test_stoichiometry.py`).

The element ledger is independent of the reactions. It adds only what crosses the vessel boundary:

R_e = initial_e + Σ inputs_e − Σ outputs_e − inventory_e

Percentages use (initial + inputs) with a 1 kg floor. Lining MgO is an input stream. Estimator corrections are booked as `estimator_bias`, never hidden.

## 3. Reactions

| ID | Reaction | Use |
|---|---|---|
| R1 | FeS + 1.5 O₂ → FeO + SO₂ | integrated |
| R2 | 3 FeO + 0.5 O₂ ⇌ Fe₃O₄ | integrated (formation) |
| R3 | Cu₂S + 1.5 O₂ → Cu₂O + SO₂ | integrated |
| R4 | 2 Cu₂O + Cu₂S → 6 Cu + SO₂ | integrated |
| R5 | Cu₂S + O₂ → 2 Cu + SO₂ | integrated, for the share not sent through R3/R4 |
| R6 | 2 Cu + 0.5 O₂ ⇌ Cu₂O | overall = R11 + R9, not integrated |
| R7 | FeS + 3 Fe₃O₄ ⇌ 10 FeO + SO₂ | integrated toward the right only |
| R8 | [S] + O₂ → SO₂ | overall = 2 R11 + R12, not integrated |
| R9 | 2 Cu + [O] ⇌ Cu₂O | integrated above O saturation |
| R10 | Cu₂O + FeS ⇌ Cu₂S + FeO | integrated both ways; the equilibrium extent is solved jointly in FeS and Cu₂O, which stays stable when FeS is a trace |
| R11 | 0.5 O₂ → [O] | integrated |
| R12 | [S] + 2 [O] ⇌ SO₂ | integrated above equilibrium |
| R13 | Cu₂S ⇌ 2 Cu + [S] | integrated both ways |
| R14 | 2 FeO + SiO₂ ⇌ Fe₂SiO₄ | reporting equivalent only |

A Cu₂S extent goes through R5 **or** R3, never both. `test_no_double_route` closes the oxygen account from the extents alone.

## 4. Thermochemistry

Basis: elements in their reference state at 298.15 K have h = 0. Units kJ/mol = MJ/kmol.

* Melt species: h(T) = h₁₅₀₀ + c_p(T − 1500), s(T) = s₁₅₀₀ + c_p ln(T/1500). Accepted range 1173–1823 K; outside it the solver stops with a diagnostic.
* Feed gases: Shomate polynomials. Freeboard gas: the same enthalpies linearised about 1500 K, used identically in the bath and the ledger.
* ΔG° = Σν(h − Ts); K = exp(−ΔG°/RT); ΔG = ΔG° + RT ln Q, with pressures relative to 1 atm.
* Dissolved [S] and [O] use the 1 wt% standard state in copper.

| Species | Anchor | Source |
|---|---|---|
| FeS | H 15.570 kJ/mol, S 195.665 J/mol·K at 1600 K | NIST-JANAF Fe-025 |
| FeO | H −165.495, S 174.026 at 1700 K | NIST-JANAF Fe-020 |
| Fe₃O₄ | H −913.051, S 440.770 at 1300 K | NIST-JANAF Fe-032 |
| Cu₂O | H −0.210, S 264.163 at 1600 K | NIST-JANAF Cu-021 |
| Cu(l), O₂, N₂, SO₂, H₂O | Shomate coefficients | NIST Chemistry WebBook (Chase 1998), checked coefficient by coefficient against the web pages on 2026-12-22; H₂O below 500 K extrapolates its 500–1700 K fit |
| Cu₂S | H 42.9, S 285.2 at 1500 K | Built from rounded handbook-style transition data: **verify** |
| SiO₂, CaO, MgO, Al₂O₃ | rounded values at 1500 K | **verify**; silicate mixing enthalpy neglected |
| [O], [S] in Cu | ΔG = −85353 + 18.54T; −119662 + 25.23T J/mol | Sigworth–Elliott form: **verify** |

Checks at 1473 K: ΔG°(R4) = −47.6 kJ, ΔG°(R10) = −137.3 kJ, K(R12) = 97.

Activities: matte sulfides ideal on a mole-fraction basis; slag FeO and Cu₂O on a cation-fraction basis with constant coefficients (`g_feo`, `g_cu2o`); Fe₃O₄ relative to solid saturation. These are simplifications, not CALPHAD.

### Slag surrogates (illustrative)

Magnetite solubility rises linearly with temperature. Liquidus = base + magnetite term + quadratic SiO₂/Fe term + MgO term. Viscosity = Arrhenius × silica factor × Einstein–Roscoe solids factor. Edit them in `config/thermo.yaml`. A licensed thermochemical tool or a user equilibrium table can replace `app/physics/slag.py`: keep the three function signatures and return values with the same units.

SiO₂/Fe always means kg SiO₂ per kg **elemental** Fe, Fe²⁺ and Fe³⁺ together. The inverse and the FeO-equivalent ratio are also returned under explicit names.

## 5. Kinetics and the oxygen budget

Oxygen uptake η = (1 − e^−NTU) · W/(W + W_half).

NTU = NTU_ref (h_sub/h_ref)^a (q_ref/q_tuyere)^b · Arrhenius · (0.6 + 0.4·availability) · `util_mult` · `ntu_cu_factor` (copper blow only)

W is the sum of path weights: FeS, FeO, Cu₂S and dissolved oxygen, each scaled by activity and contact. The same η·O₂ is shared among all paths; unused oxygen leaves as slip. `util_mult` is the one factor that calibration, the estimator and the learned model may change, so efficiency is never applied twice. The copper-blow factor, 0.83, reflects the lower uptake published for that stage. The default batch averages about 92 % uptake in the slag blow and 85 % in the copper blow.

Extents are limited by inventory. Steps with an equilibrium relax exponentially toward it: Δξ = distance·(1 − e^−kΔt). No clipping is needed and no inventory can go negative.

Flux dissolves at a first-order rate gated by temperature and by silica saturation. Coolant melts at a first-order rate gated by superheat. Each brings its enthalpy into the bath in proportion.

Entrainment relaxes toward a blast- and viscosity-dependent target while blowing and toward a low resting value during holds. Droplets turn over: a share returns to the bath at each step and is replaced from the present matte, or from copper once the matte is gone. Restriction (`accretion`) and `wear` are bounded risk proxies. They are not thickness measurements. Restriction grows more slowly with oxygen enrichment and stops at 36 % O₂; the linear form is an assumption.

## 6. Energy

Absolute enthalpy. Reaction heat is already inside the species enthalpies and is **never added again**:

dH_bath/dt = H_blast + H_dissolving solids + H_MgO − H_gas − H_dust − Q_mouth − Q_lining

T follows in closed form from H because condensed c_p values are constant.

* Hot face: bath convection on the wetted area in parallel with cavity radiation and gas convection on the dry area, solved with conduction into the first node.
* Lining: working brick (two nodes), safety brick, shell. Shell loss = εσA(T⁴ − T_a⁴) + hA(T − T_a).
* Mouth: net radiation and convection, with view factors for blowing, open and covered. Its area is excluded from the lining area.

Sign convention: every Q above is positive when it leaves the bath. The Sankey in the GUI uses a sensible-heat view, integrated from the trajectory; the ledger uses the absolute basis.

## 7. Geometry

Circular-segment relation, inverted through a table that is uniform in area. Surfaces stay horizontal under tilt. Positive tilt lowers the mouth and raises the tuyere line. Submergence, wetted area and fill come from the same functions.

## 8. Numerics

Operator-split, positivity-preserving fixed step (default 2 s, telemetry every 30 s). Halving the step changes key fixed-time outputs by less than 1 % (`tests/regression/test_convergence.py`). A state outside the property range raises `SolverFailure`; the last valid snapshot stays and advice stops.

## 9. Estimator, learned model, MPC

* **Estimator**: constrained unscented filter on [ln uptake, ln heat loss, FeS, T]. Late assays are applied as an innovation computed at the *sample* time. Copper, slag silica and dissolved oxygen follow the model and are not independently observable.
* **Learned model**: gradient-boosted trees predict ln(uptake). Output is capped at |ln m| ≤ 0.35 and reverts to 1.0 when inputs are stale, out of distribution, or the artifact hash is wrong. It changes a rate, so mass and energy still close.
* **MPC**: SLSQP single shooting over four blocks (4, 6, 8, 12 min) with the same kernel at a 20 s step. Constraints are tightened once if any of three uptake/heat-loss scenarios violates them. Magnetite is the only softened constraint. Only the first block is offered.

A bath already outside its temperature limits does not block advice. The plan may then overshoot by at most 6 K while the controls ramp, and it must end the horizon cooler (or no colder, after a cold start).

## 10. Worked examples

**FeS oxidation.** 1 kmol FeS (87.905 kg) + 1.5 kmol O₂ (47.997 kg) → 1 kmol FeO (71.844 kg) + 1 kmol SO₂ (64.058 kg). Both sides are 135.902 kg.

**Cu₂S conversion.** 1 kmol Cu₂S (159.152 kg) + 1 kmol O₂ (31.998 kg) → 2 kmol Cu (127.092 kg) + 1 kmol SO₂ (64.058 kg). Both sides are 191.150 kg.

**Heat of R1 at 1500 K.** h(FeO) + h(SO₂) − h(FeS) − 1.5 h(O₂) = −483.8 MJ per kmol FeS.

**Normal volume.** 26.8 kmol/min of dry blast × 22.414 = 600 Nm³/min at 273.15 K and 101 325 Pa.

## 11. Parameter catalogue

`config/demo_plant.yaml` holds value, unit, provenance, source, range, uncertainty, status and date for each parameter. The GUI shows the same register under *Plant and settings*.

## 12. Sources

* NIST-JANAF tables (janaf.nist.gov) and the NIST Chemistry WebBook, for the anchors above.
* Published converter practice, listed with links in the literature check. Each parameter record also names its source, or says that none was found.
