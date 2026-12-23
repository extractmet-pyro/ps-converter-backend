"""End-to-end smoke check against a running backend:  python scripts/smoke_test.py http://127.0.0.1:8000"""
import json, sys, time, urllib.error, urllib.request
B = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/"); TOK = None
def call(m, p, body=None, raw=False):
    r = urllib.request.Request(B + p, method=m, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + TOK} if TOK else {})})
    with urllib.request.urlopen(r, timeout=120) as f: d = f.read(); return d if raw else json.loads(d)
def wait(j, n=300):
    while True:
        x = call("GET", f"/api/v1/jobs/{j}")["data"]
        if x["status"] not in ("QUEUED", "RUNNING"): return x
        time.sleep(0.7); n -= 1
        if n < 0: raise SystemExit("job did not finish")
def ok(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name, info)
    if not cond: raise SystemExit(1)
ok("live", call("GET", "/health/live")["status"] == "ok"); ok("ready", call("GET", "/health/ready")["status"] == "ready")
try: call("GET", "/api/v1/materials"); ok("auth required", False)
except urllib.error.HTTPError as e: ok("auth required", e.code == 401)
TOK = call("POST", "/api/v1/auth/session", dict(role="engineer"))["data"]["token"]; ok("sandbox session", bool(TOK))
b = call("POST", "/api/v1/batches", dict(name="Smoke", scenario="standard"))["data"]; bid = b["batch_id"]; ok("batch created", b["stage"] == "IDLE", bid)
s = call("POST", f"/api/v1/batches/{bid}/simulation/step", dict(minutes=30))["data"]; ok("stepped 30 min", s["stage"] == "SLAG_BLOW" and s["current"]["T_C"] > 1100, f"{s['stage']} {s['current']['T_C']:.0f} C")
j = wait(call("POST", f"/api/v1/batches/{bid}/mpc/jobs", {})["data"]["id"]); r = j["result"]; ok("MPC job", j["status"] == "DONE" and r["status"] in ("OPTIMAL", "FEASIBLE_SUBOPTIMAL"), f"{r['status']} in {r.get('solve_time_s', 0):.1f} s")
v = call("POST", f"/api/v1/batches/{bid}/recommendations/{r['id']}/review", dict(decision="REJECTED", reason="smoke test"))["data"]; ok("review recorded", v["review"] == "REJECTED")
j = wait(call("POST", f"/api/v1/batches/{bid}/simulation/run_to_end", {})["data"]["job"]["id"]); s = call("GET", f"/api/v1/batches/{bid}/state")["data"]; ok("ran to end", s["status"] == "COMPLETE", f"{s['t_min']:.0f} min")
x = call("GET", f"/api/v1/batches/{bid}/balances")["data"]; res = max(abs(e["residual_pct"]) for e in x["elements"]); ok("element balance", res < 1e-6, f"max residual {res:.1e} %"); ok("energy balance", abs(x["energy"]["residual_pct"]) < 1e-6, f"{x['energy']['residual_pct']:.1e} %")
bl = [p for p in x["materials"]["outputs"] if p["stream"] == "blister copper"][0]; ok("blister tapped", bl["composition_pct"]["Cu"] > 98.5, f"{bl['mass_kg']/1000:.1f} t, Cu {bl['composition_pct']['Cu']:.2f} %")
for f in ("csv", "xlsx", "html"): ok("export " + f, len(call("GET", f"/api/v1/batches/{bid}/report?format={f}", raw=True)) > 5000)
print("SMOKE TEST PASSED")
