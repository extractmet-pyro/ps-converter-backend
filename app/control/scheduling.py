"""Supervisory multi-converter schedule: discrete start-time proposals that respect acid-plant gas load, shared oxygen and matte arrivals.
Proposals only; every stage change still needs operator confirmation."""
from itertools import product

def cycle_from_history(h, step_min=5):
    """Compress a batch history to (hood gas Nm3/min, added oxygen Nm3/min) on a step_min grid."""
    out = []; nxt = 0.0
    for t, g, o in zip(h["t_min"], h["hood_nm3min"], h["oxygen"]):
        if t >= nxt: out.append((g, o)); nxt += step_min
    return out

def schedule(profile, n_conv=3, gas_cap=2800.0, ox_cap=1e9, step_min=5, matte_ready_min=(0, 60, 120), max_delay_min=240, grid_min=20):
    """Exhaustive search over start delays (small, transparent problem). Minimises makespan, then peak gas. Returns proposals and load curve."""
    rng = range(0, max_delay_min + 1, grid_min); best = None; L = len(profile)
    ready = list(matte_ready_min)[:n_conv] + [0] * max(0, n_conv - len(matte_ready_min))
    for ds in product(rng, repeat=n_conv - 1):
        st = [ready[0]] + [ready[i + 1] + d for i, d in enumerate(ds)]; T = max(st) // step_min + L; gas = [0.0] * (T + 1); ox = [0.0] * (T + 1)
        for s in st:
            k = s // step_min
            for i, (g, o) in enumerate(profile): gas[k + i] += g; ox[k + i] += o
        over = sum(max(0.0, g - gas_cap) for g in gas) + sum(max(0.0, o - ox_cap) for o in ox)
        key = (round(over, 3), max(st), max(gas))
        if best is None or key < best[0]: best = (key, st, gas, ox)
    key, st, gas, ox = best; naive = [0.0] * (max(ready) // step_min + L + 1)
    for s in ready:
        for i, (g, _) in enumerate(profile): naive[s // step_min + i] += g
    return dict(feasible=key[0] == 0, starts_min=st, matte_ready_min=ready, step_min=step_min, gas_nm3min=gas, naive_gas_nm3min=naive, oxygen_nm3min=ox, gas_cap=gas_cap, makespan_min=max(st) + L * step_min, status="PROPOSAL_NEEDS_CONFIRMATION")
