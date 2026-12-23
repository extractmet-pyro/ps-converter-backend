"""Independent advice gates. Any failure suppresses the recommendation; none of them can be relaxed by the optimiser."""
def check(tw, est_health, *, data_fresh=True, acid_ok=True, hood_ok=True, interlocks_ok=True, ml=None, failure=None, estimator_required=True):
    r = []
    if tw.stage not in ("SLAG_BLOW", "COPPER_BLOW") or tw.ctl["flow"] <= 0: r.append(("NOT_BLOWING", "Advice applies only during an active blow"))
    if failure: r.append(("MODEL_FAILURE", str(failure)))
    if not data_fresh: r.append(("STALE_DATA", "Process data older than the configured timeout"))
    if not acid_ok: r.append(("ACID_PLANT_PERMISSIVE", "Acid-plant permissive absent or unknown"))
    if not hood_ok: r.append(("HOOD_PERMISSIVE", "Hood/capture permissive absent or unknown"))
    if not interlocks_ok: r.append(("INTERLOCK_DENIED", "Plant interlock status denies or is unknown"))
    if estimator_required and est_health and not est_health["ok"]: r += [("ESTIMATOR_" + f, "State estimate too uncertain for advice") for f in est_health["flags"]]
    if tw.T and not (1323 < tw.T < 1773): r.append(("OUT_OF_MODEL_DOMAIN", "Bath temperature outside validated property range"))
    return [dict(code=a, message=b) for a, b in r]
