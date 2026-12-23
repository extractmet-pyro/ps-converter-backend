"""Causal feature vector. Uses only values known at decision time: sensors, estimator output and elapsed quantities."""
NAMES = ["is_copper", "blast_per_tuyere", "o2_pct", "T_C", "matte_t", "metal_t", "fe_pct", "level_m", "pressure_kPa", "accretion", "slag_solid_pct", "magnetite_pct", "an_so2", "an_o2", "so2_slope", "o2_slope", "min_since_blow", "o2_per_t", "est_ln_util"]

def build(h, i, n_tuy, sc=1.0, est_ln_util=0.0):
    """h: history dict of lists, i: index (inclusive). No element beyond i is touched."""
    g = lambda k, d=0.0: (h[k][i] if h[k][i] is not None else d)
    j = max(0, i - 6); dt = max(0.5, h["t_min"][i] - h["t_min"][j]); k = i
    while k > 0 and h["stage"][k - 1] == h["stage"][i]: k -= 1
    return [1.0 if h["stage"][i] == "COPPER_BLOW" else 0.0, g("blast") / max(1, n_tuy), g("blast_O2_pct", 21.0), g("T_C", 1200.0), g("matte_kg") / 1000 / sc, g("metal_kg") / 1000 / sc, g("matte_Fe"), g("level_m"), g("blast_kPa"), g("accretion"),
            g("slag_solid_pct"), g("slag_Fe3O4"), g("an_SO2"), g("an_O2"), (g("an_SO2") - (h["an_SO2"][j] or 0)) / dt, (g("an_O2") - (h["an_O2"][j] or 0)) / dt, h["t_min"][i] - h["t_min"][k], g("o2_total_nm3") / max(1.0, g("matte_total_kg")) * 1000, est_ln_util]
