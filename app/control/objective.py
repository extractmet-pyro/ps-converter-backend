"""Normalised stage cost. Oxygen is charged once (as O2), never again as blast volume."""
def cost(r, moves, u0, cfg, pred, refs):
    w, sc = cfg["mpc"]["weights"], cfg["mpc"]["scales"]; tt = refs["T_ref"]; n = len(r["T"]) - 1; J = {}
    J["temperature"] = w["temperature"] * sum(((x - tt) / sc["temperature_K"]) ** 2 for x in r["T"][1:]) / n
    H = refs["horizon_min"]
    if pred.slag:
        J["progress"] = w["progress"] * max(0.0, r["fe"][-1] - pred.target) / max(0.5, r["fe"][0] - pred.target) * 2 + w["progress"] * r["t"][-1] / H
        rr = [x for x in r["ratio"][1:] if x is not None]; J["slag_ratio"] = w["ratio"] * sum(((x - refs["ratio"]) / sc["ratio"]) ** 2 for x in rr) / max(1, len(rr))
        J["flux_carryover"] = w["flux"] * r["flux_kg"] / 1000
    else:
        J["progress"] = w["progress"] * max(0.0, r["s"][-1] - pred.target) / max(0.05, r["s"][0] - pred.target) * 2 + w["progress"] * r["t"][-1] / H
        J["overblow"] = w["overblow"] * max(0.0, r["o"][-1] - refs["o_max"]) ** 2 / 0.04
    J["copper_loss"] = w["cu_loss"] * r["cu_slag_kg"] / sc["cu_loss_kg"]
    J["oxygen"] = w["o2"] * r["o2_nm3"] / refs["o2_scale"]
    p = u0; mv = 0.0
    for m in moves: mv += sum(((a - b) / s) ** 2 for a, b, s in zip(m, p, refs["move_scale"])); p = m
    J["move"] = w["move"] * mv / len(moves)
    # magnetite is the only softened constraint; it is meaningful for the working slag of the slag blow, not for the retained film in the copper blow
    J["slack"] = w["slack"] * (max(0.0, r["mt"][-1] - max(refs["mt_max"], 0.9 * r["mt"][1])) / 10) ** 2 if pred.slag else 0.0
    return sum(J.values()), J
