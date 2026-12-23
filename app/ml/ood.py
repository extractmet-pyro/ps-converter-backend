"""Out-of-distribution check: feature envelope plus Mahalanobis distance."""
import math
def fit(X):
    import numpy as np
    X = np.asarray(X, float); mu = X.mean(0); sd = X.std(0) + 1e-9; Z = (X - mu) / sd
    P = np.linalg.pinv(np.cov(Z.T) + 0.05 * np.eye(X.shape[1])); d = np.sqrt(np.einsum("ij,jk,ik->i", Z, P, Z))
    span = X.max(0) - X.min(0)
    return dict(mu=mu.tolist(), sd=sd.tolist(), P=P.tolist(), lo=(X.min(0) - 0.05 * span - 1e-6).tolist(), hi=(X.max(0) + 0.05 * span + 1e-6).tolist(), thr=float(np.quantile(d, 0.997)))
def check(o, x, names):
    z = [(a - m) / s for a, m, s in zip(x, o["mu"], o["sd"])]
    d2 = sum(z[i] * sum(o["P"][i][j] * z[j] for j in range(len(z))) for i in range(len(z)))
    d = math.sqrt(max(0.0, d2)); out = [n for n, a, l, h in zip(names, x, o["lo"], o["hi"]) if not l <= a <= h]
    return dict(ood=bool(out) or d > o["thr"], distance=d, threshold=o["thr"], outside=out)
