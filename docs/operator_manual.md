# Operator manual

The desk is a simulator and adviser. It cannot move a plant actuator.

## Header and heat strip

Batch, mode, stage, clock, simulation controls, connection state and the *Synthetic demo* mark stay visible on every screen. The strip below is the whole batch as one bar, coloured by bath temperature, notched at each stage change.

## Screens

| Screen | Use it to |
|---|---|
| Overview | See the state, the recipe and the main trends |
| 3D converter | Look inside. Cutaway, half section, five views, labels, save a picture |
| Section schematic | Read depths, lining, temperatures and flows on a scaled drawing |
| Plant flowsheet | Follow the cycle from concentrate to anodes. Select a unit for its streams |
| Inputs and events | Charge, set blast and feeds, skim, tap, set simulated permissives, read the ledger |
| Chemistry and phases | Compositions, phase masses, ternary paths |
| Reactions and kinetics | Oxygen split, Gibbs energies, potentials, reaction library |
| Heat and mass balances | Element and heat flow diagrams, reconciliation table, residuals |
| Refractory and heat loss | Profile through the lining, node temperatures, loss by path |
| Slag and copper loss | SiO₂/Fe, magnetite, viscosity, dissolved and entrained copper |
| Blast, gas, acid plant | Generated, captured and fugitive gas, analyser lag, acid-plant envelope |
| Estimator and endpoint | Estimate with bands, time to target, whether advice is allowed |
| MPC advice | Ask for a move, read the reasons, record a decision |
| What-if and schedule | Branch the batch, compare up to six runs, stagger converters |
| Feeds and products | Weight and composition of every stream, with trajectories |
| Trends and replay | Pick four signals, load a historian CSV |
| Alarms and diagnostics | Advisories, checks, audit trail |
| Batch report | Preview and export Excel, CSV, HTML, JSON; cost from your own rates |
| Materials and recipe | Vessel size, dimensions, lining, assays, recipe |
| ML and calibration | Check against published ranges, installed models, held-out errors, controller comparison |
| Plant and settings | Role, theme, batches, parameter register, limits, tags |

## Run the standard cycle

1. Press **Start**. Choose a speed, or **Run to end**.
2. Pause at any time. **Step 5 min** advances and stops.
3. Open **MPC advice** during a blow and press **Calculate advice**.
4. Read *Why* and the constraint table. Record accepted or rejected, with a reason.
5. After the tap, open **Batch report** and export.

## Run by hand

1. **Inputs and events → Switch to manual events**.
2. Charge matte. Add flux. Start the slag blow. Apply flux and coolant rates.
3. Stop the blow at the iron target. Skim. Charge again if needed.
4. Start the copper blow. Stop at the sulfur target. Hold. Tap.

Refusals say why: for example a charge that exceeds the fill limit, or a tap with no metal present.

## Read the numbers

* **Simulated** is the model's truth. **Measured** has noise, delay and sampling. **Estimated** is inferred from measured signals only.
* Endpoint ranges are 80 % intervals; trend bands are 90 %.
* A dash means *not available*. It never means zero.

## Confidence and withheld advice

Advice is withheld when data are stale, the estimate is too uncertain, a permissive is missing, the solver times out, or no feasible move exists. The desk then offers nothing. It does not say that the last settings are safe. If the bath is already outside its temperature limits, advice aims to bring it back and says so. Follow the site procedure for an excursion first. Follow the plant-approved procedure.

## Troubleshooting

| You see | Meaning and action |
|---|---|
| Reconnecting, Polling | The stream dropped. The desk retries and polls meanwhile |
| Blocked by permissive | A simulated permissive is absent. Restore it in *Inputs and events* |
| Stopped: model failure | The state left the property range. The last valid state is kept. Reset or start a new batch |
| "needs the 'engineer' role" | Change role in *Plant and settings* (demo) |
| "may keep 6 batches" | Delete an old batch in *Plant and settings* |
