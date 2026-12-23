# Commissioning path

A staged qualification. Each gate needs named approval. The demo has passed none of them.

1. **Data and scope.** Drawings, lining condition, tuyere line, assay methods, tag list, historian extract of at least 50 complete cycles across campaigns.
2. **Configuration.** Fill `config/demo_plant.yaml` with plant values, provenance and approvals. A non-synthetic profile is rejected until every critical limit is `plant-approved`.
3. **Historical replay.** Import cycles as CSV. Check mass reconciliation first, then heat, then rates.
4. **Calibration.** Order: assays and masses; thermochemistry; heat loss and thermal mass; uptake and rates; entrainment and dust; sensor delay; filter covariance; learned residual. Fit within bounds, inspect correlations, hold out later campaigns.
5. **Independent review.** Metallurgist outside the project checks tendencies, balances and held-out errors against limits the site has set.
6. **FAT** on plant hardware, then **HAZOP/LOPA** as the site requires. The checklist below is a prompt, not a hazard study.
7. **Shadow mode.** Read-only data. Compare advice with operator decisions for several weeks. No display in the control room until reviewed.
8. **SAT, training, limited advisory use** under supervision, with rollback rehearsed.
9. **Formal authorisation** and management of change for each later model, limit or configuration change.

Supervised automatic Level-2 integration is a separate project with its own hazard review and independent interlocks.

## Connecting data

* `app/integrations/historian.py` defines a read-only interface and a generic SQL-view reader.
* `app/integrations/opcua_readonly.py` wraps read only and needs `pip install asyncua`. It has **not** been run against a live server.
* Run either from an approved gateway. Post rows to `/api/v1/batches/{id}/telemetry` on a batch in SHADOW mode. Send late assays with `sample_time_s`.

## Prompts for the hazard and change review

- [ ] Who may see advice, and what do they do when it is withheld?
- [ ] Which hardwired and DCS permissives stay independent of this software?
- [ ] Moisture and charge suitability: who approves, and how is it shown?
- [ ] Hood, acid-plant trip and low-pressure cases: does the desk go blank or stale, and is that obvious?
- [ ] Loss of each sensor, clock error, late assay, wrong ladle weight
- [ ] Rollback of model, limits and application, tested
- [ ] Alarm philosophy: advisories never share the certified alarm list

## Data needed from the plant

Vessel and lining drawings; tuyere count, bore, blocked log; blast and oxygen flow, pressure, purity; matte, slag, blister and flux assays with sample and release times; ladle and slag weights; matte Fe and S; cold-charge type, analysis and temperature; bath temperature method; hood gas flow, SO₂, O₂ with calibration records; shell scans; punching and relining logs; acid-plant envelope; approved operating limits.
