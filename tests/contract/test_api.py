import json, time, pytest
def wait(c, h, j):
    for _ in range(400):
        r = c.get(f"/api/v1/jobs/{j}", headers=h).json()["data"]
        if r["status"] not in ("QUEUED", "RUNNING"): return r
        time.sleep(.2)
    raise AssertionError
def new(c, h, **k): r = c.post("/api/v1/batches", json=dict(name="t", **k), headers=h); assert r.status_code == 201, r.text; return r.json()["data"]["batch_id"]
def test_health(client): assert client.get("/health/live").status_code == 200; assert client.get("/health/ready").json()["status"] == "ready"
def test_auth_required_and_bad_token(client): assert client.get("/api/v1/config").status_code == 401; assert client.get("/api/v1/config", headers={"Authorization": "Bearer x.y.z"}).status_code == 401
def test_envelope_and_no_nan(client, auth):
    h = auth(); b = new(client, h); r = client.get(f"/api/v1/batches/{b}/state", headers=h); j = r.json(); assert {"request_id", "batch_id", "timestamp_utc", "state_version", "mode", "data_quality", "units", "model_version", "config_version", "data"} <= set(j); assert "NaN" not in r.text and "Infinity" not in r.text
def test_role_gating(client, auth):
    v = auth("viewer"); assert client.post("/api/v1/batches", json={}, headers=v).status_code == 403; o = auth("operator"); assert client.post("/api/v1/batches", json=dict(overrides=dict(geometry=dict(tuyere_count=40, tuyeres_available=38))), headers=o).status_code == 403; b = new(client, o); assert client.post(f"/api/v1/batches/{b}/recommendations/x/review", json=dict(decision="ACCEPTED"), headers=o).status_code == 403
def test_tenant_isolation(client, auth): a, b = auth(), auth(); x = new(client, a); assert client.get(f"/api/v1/batches/{x}/state", headers=b).status_code == 404; assert client.delete(f"/api/v1/batches/{x}", headers=b).status_code == 404
def test_schema_rejection(client, auth):
    h = auth(); assert client.post("/api/v1/batches", json=dict(bogus=1), headers=h).status_code == 422; r = client.post("/api/v1/batches", json=dict(overrides=dict(geometry=dict(shell_inner_diameter_m=50))), headers=h); assert r.status_code == 422 and r.json()["error"]["code"] == "OUT_OF_RANGE"; assert client.post("/api/v1/batches", content='{"seed": NaN}', headers={**h, "Content-Type": "application/json"}).status_code == 422
def test_spec_charge_request(client, auth):
    h = auth(); b = new(client, h, auto=False); s = client.get(f"/api/v1/batches/{b}/state", headers=h).json(); ev = dict(event_type="MATTE_CHARGE", mass_kg=1000, temperature_K=1473.15, assay_mass_fraction=dict(Cu=.55, Fe=.20, S=.25), event_time="2026-01-01T00:00:00Z", expected_version=s["state_version"], idempotency_key="demo-event-001"); r = client.post(f"/api/v1/batches/{b}/events", json=ev, headers=h); assert r.status_code == 200, r.text; d = r.json()["data"]; assert d["event"]["payload"]["reconciliation"]["adjustment_pct"]; assert d["state"]["phases"]["matte"]["mass_kg"] == pytest.approx(1000, rel=.02)
    again = client.post(f"/api/v1/batches/{b}/events", json=ev, headers=h).json()["data"]; assert again["duplicate"]; ev2 = dict(ev, idempotency_key="x2"); assert client.post(f"/api/v1/batches/{b}/events", json=ev2, headers=h).status_code == 409
def test_invalid_transition_is_400(client, auth): h = auth(); b = new(client, h, auto=False); r = client.post(f"/api/v1/batches/{b}/events", json=dict(event_type="TAP", fraction=.9), headers=h); assert r.status_code == 400 and "error" in r.json()
def test_manual_batch_through_api(client, auth):
    h = auth(); b = new(client, h, auto=False); p = lambda **k: client.post(f"/api/v1/batches/{b}/events", json=k, headers=h); step = lambda m: client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=m), headers=h).json()["data"]
    assert p(event_type="MATTE_CHARGE", mass_kg=95000).status_code == 200; assert p(event_type="FLUX_CHARGE", mass_kg=3500, material="silica_flux").status_code == 200; assert p(event_type="START_SLAG_BLOW", flow_nm3min=620, o2_fraction=.22).status_code == 200; assert p(event_type="SET_CONTROLS", flux_kgmin=90, coolant_kgmin=150).status_code == 200; assert step(30)["stage"] == "SLAG_BLOW"; assert p(event_type="STOP_BLOW").status_code == 200; assert p(event_type="SKIM", fraction=.8).status_code == 200; assert p(event_type="SET_CONTROLS", flux_kgmin=9999).status_code == 400
    x = client.get(f"/api/v1/batches/{b}/balances", headers=h).json()["data"]; assert max(abs(e["residual_pct"]) for e in x["elements"]) < 1e-6; assert abs(x["materials"]["totals"]["closure_pct"]) < 1e-6
def test_mpc_job_review_and_suppression(client, auth):
    h = auth(); b = new(client, h); client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=30), headers=h); j = client.post(f"/api/v1/batches/{b}/mpc/jobs", json=dict(deadline_s=60), headers=h).json()["data"]["id"]; r = wait(client, h, j); assert r["status"] == "DONE" and r["result"]["actionable"]; before = client.get(f"/api/v1/batches/{b}/state", headers=h).json()["data"]["controls"]
    v = client.post(f"/api/v1/batches/{b}/recommendations/{r['result']['id']}/review", json=dict(decision="ACCEPTED", reason="ok"), headers=h); assert v.status_code == 200; assert client.get(f"/api/v1/batches/{b}/state", headers=h).json()["data"]["controls"] == before          # acceptance moves nothing
    client.post(f"/api/v1/batches/{b}/events", json=dict(event_type="SET_PERMISSIVE", permissive="hood", value=False), headers=h); j = client.post(f"/api/v1/batches/{b}/mpc/jobs", json={}, headers=h).json()["data"]["id"]; r = wait(client, h, j)["result"]; assert r["status"] == "SUPPRESSED" and not r["actionable"] and r["reasons"][0]["code"] == "HOOD_PERMISSIVE"
def test_acid_plant_blocks_blow(client, auth): h = auth(); b = new(client, h, scenario="acid_unavailable"); s = client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=20), headers=h).json()["data"]; assert s["status"] == "BLOCKED" and s["failure"]["reason"] == "ACID_PLANT_PERMISSIVE"
def test_alarm_ack_does_not_clear(client, auth): h = auth(); b = new(client, h, scenario="acid_unavailable"); a = client.post(f"/api/v1/batches/{b}/alarms/ACID_PLANT_PERMISSIVE/ack", headers=h).json()["data"]; assert a[0]["acknowledged"] and a[0]["code"] == "ACID_PLANT_PERMISSIVE"
def test_restart_recovery(client, auth):
    h = auth(); b = new(client, h); client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=25), headers=h); svc = client.app.state.svc; r = svc.live[b]; svc.save(r); t, n = r.tw.s.t, list(r.tw.s.n); r.status = "RUNNING"; svc.live.pop(b); s = client.get(f"/api/v1/batches/{b}/state", headers=h).json()["data"]; q = svc.live[b]; assert q is not r and q.tw.s.t == t and q.tw.s.n == n and s["status"] == "PAUSED"
def test_concurrent_mutation(client, auth):
    from concurrent.futures import ThreadPoolExecutor
    h = auth(); b = new(client, h, auto=False)
    with ThreadPoolExecutor(8) as ex: r = list(ex.map(lambda i: client.post(f"/api/v1/batches/{b}/events", json=dict(event_type="MATTE_CHARGE", mass_kg=2000, idempotency_key="same"), headers=h).status_code, range(8)))
    assert r == [200] * 8; s = client.get(f"/api/v1/batches/{b}/state", headers=h).json()["data"]; assert s["phases"]["matte"]["mass_kg"] < 2100
def test_websocket(client, auth):
    h = auth(); b = new(client, h); tok = h["Authorization"][7:]
    with client.websocket_connect(f"/api/v1/ws/batches/{b}") as ws: ws.send_json(dict(token=tok, since=0)); m = ws.receive_json(); assert m["type"] == "snapshot" and m["state"]["batch_id"] == b and m["seq"] == 1; client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=5), headers=h); m = ws.receive_json(); assert m["type"] == "delta" and m["trend"]["since"] >= 1 and m["trend"]["series"]["t_min"]
    with client.websocket_connect(f"/api/v1/ws/batches/{b}") as ws:
        ws.send_json(dict(token="bad"))
        with pytest.raises(Exception): ws.receive_json()
def test_cors(client): o = "http://localhost:5173"; r = client.options("/api/v1/config", headers={"Origin": o, "Access-Control-Request-Method": "GET"}); assert r.headers["access-control-allow-origin"] == o; assert "access-control-allow-origin" not in client.options("/api/v1/config", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}).headers
def test_replay_shadow_scenario_reports(client, auth):
    h = auth(); b = new(client, h, mode="REPLAY"); s = client.post(f"/api/v1/batches/{b}/simulation/step", json=dict(minutes=40), headers=h).json()["data"]; assert s["stage"] == "SLAG_BLOW" and s["measured"]["so2"] is not None
    b2 = new(client, h, mode="SHADOW"); rows = [dict(time_s=0, event="MATTE_CHARGE", mass_kg=90000, Cu=58, Fe=16.9, S=22.6, temperature_K=1473), dict(time_s=300, event="SLAG_BLOW", blast_nm3min=620, o2_fraction=.22)] + [dict(time_s=300 + 60 * i, blast_nm3min=620, o2_fraction=.22, flux_kgmin=90, so2_pct=6.2, o2_pct=12.7, bath_T_K=1470 + i if i % 5 == 0 else None) for i in range(1, 15)]; r = client.post(f"/api/v1/batches/{b2}/telemetry", json=dict(rows=rows), headers=h).json()["data"]; assert r["accepted"] == 16 and r["state"]["stage"] == "SLAG_BLOW" and not r["errors"]; assert client.post(f"/api/v1/batches/{b2}/telemetry", json=dict(rows=[dict(time_s=1)]), headers=h).status_code == 422; assert client.post(f"/api/v1/batches/{b}/telemetry", json=dict(rows=rows), headers=h).status_code == 400
    j = client.post("/api/v1/scenarios", json=dict(label="x", batch_id=b2 and new(client, h), changes=dict(flow=600)), headers=h).json()["data"]["id"]; r = wait(client, h, j); assert r["status"] == "DONE" and r["result"]["kpis"]
    for f in ("json", "csv", "xlsx", "html"): assert client.get(f"/api/v1/batches/{b}/report?format={f}", headers=h).status_code == 200
    f = client.get(f"/api/v1/batches/{b}/flowsheet", headers=h).json()["data"]; assert max(abs(v) for v in f["closure_pct"].values()) < 1e-6
    assert client.get("/api/v1/audit", headers=h).json()["data"]; assert client.get("/api/v1/models", headers=h).json()["data"]["registry"]["uptake_hybrid"]["hash_ok"]
def test_rate_limit():
    from app.dependencies import Bucket
    b = Bucket(1, 5); assert [b.take("k") for _ in range(7)].count(True) == 5
def test_migrations_idempotent(tmp_path):
    from app.storage.migrations import migrate; from app.storage.repository import make_engine
    e = make_engine(f"sqlite:///{tmp_path}/m.db"); assert migrate(e) == [1, 2] and migrate(e) == []
def test_formula_injection_neutralised(): from app.services.report_service import _safe; assert _safe("=1+1").startswith("'")
def test_openapi(client): p = client.get("/openapi.json").json()["paths"]; assert "/api/v1/batches/{bid}/mpc/jobs" in p and "/api/v1/scenarios" in p
