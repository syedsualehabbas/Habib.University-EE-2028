"""
CS 351 - Assignment 03, Part B Q1
Colour quantization with K-Means and DBSCAN (NumPy + Matplotlib only).

Run:  python Q1_quantize.py --images images --out out/q1 --k 16
"""

import argparse
import glob
import os
import time

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def load_image(path):
    """Load an image as normalized RGB (H, W, 3) float in [0, 1]."""
    img = plt.imread(path)
    if img.dtype == np.uint8:
        img = img.astype(np.float64) / 255.0
    return img[:, :, :3].astype(np.float64)


def sq_dists(X, C):
    """Pairwise squared distances (len(X), len(C)) using |x|^2 - 2x.c + |c|^2."""
    d2 = (X ** 2).sum(1)[:, None] - 2.0 * X @ C.T + (C ** 2).sum(1)[None, :]
    return np.maximum(d2, 0.0)


def downsample(img, max_side=80):
    """Nearest-neighbour downsample so that H, W <= max_side."""
    H, W = img.shape[:2]
    s = min(1.0, max_side / max(H, W))
    h, w = max(1, int(H * s)), max(1, int(W * s))
    ys = np.linspace(0, H - 1, h).astype(int)
    xs = np.linspace(0, W - 1, w).astype(int)
    return img[ys][:, xs]


def image_features(img, lam=None):
    """(N,3) RGB features; with lam also append lam*x, lam*y (x, y scaled to [0,1]) -> (N,5)."""
    H, W = img.shape[:2]
    F = img.reshape(-1, 3)
    if lam is None:
        return F
    yy, xx = np.mgrid[0:H, 0:W]
    x = xx.ravel() / max(W - 1, 1)
    y = yy.ravel() / max(H - 1, 1)
    return np.c_[F, lam * x, lam * y]


def compression_ratio(k, n_pixels):
    """CR(K) = 24 / (log2 K + 24K/n): original bits/pixel over compressed bits/pixel."""
    return 24.0 / (np.log2(k) + 24.0 * k / n_pixels)


def table_png(header, rows, path, title=None, col_w=1.7):
    """Save a table as an image (for pasting into report.pdf)."""
    fig, ax = plt.subplots(figsize=(max(4, col_w * len(header)), 0.45 * (len(rows) + 2)))
    ax.axis("off")
    t = ax.table(cellText=[[str(c) for c in r] for r in rows], colLabels=header,
                 loc="center", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(9)
    t.scale(1, 1.4)
    if title:
        ax.set_title(title, fontsize=10)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


# ----------------------------------------------------------------------
# K-Means
# ----------------------------------------------------------------------

class KMeans:
    def __init__(self, k, init="random", max_iter=50, tol=0.001,
                 seed=0, snapshot_iters=()):
        self.k = k
        self.init = init
        self.max_iter = max_iter
        self.tol = tol
        self.rng = np.random.default_rng(seed)
        self.snapshot_iters = set(snapshot_iters)

    def _init_random(self, X):
        """k distinct random points as the starting centroids."""
        return X[self.rng.choice(len(X), self.k, replace=False)].copy()

    def _init_kmeanspp(self, X):
        """K-Means++: next centre sampled with probability proportional to D(x)^2."""
        N = len(X)
        first = self.rng.integers(N)
        C = [X[first]]
        d2 = ((X - X[first]) ** 2).sum(1)
        for _ in range(1, self.k):
            if d2.sum() == 0:
                idx = self.rng.integers(N)
            else:
                idx = self.rng.choice(N, p=d2 / d2.sum())
            C.append(X[idx])
            d2 = np.minimum(d2, ((X - X[idx]) ** 2).sum(1))
        return np.array(C, dtype=float)

    def _assign(self, X, C, chunk=200000):
        """Assignment step (chunked): nearest centroid + squared distance to it."""
        N = len(X)
        labels = np.empty(N, dtype=np.int32)
        d2min = np.empty(N)
        for s in range(0, N, chunk):
            d2 = sq_dists(X[s:s + chunk], C)
            l = d2.argmin(1)
            labels[s:s + chunk] = l
            d2min[s:s + chunk] = d2[np.arange(len(l)), l]
        return labels, d2min

    def fit(self, X):
        """
        Lloyd's algorithm, fully vectorised.
        Stops when fewer than tol*N points change cluster, or after max_iter iterations.
        Empty clusters are re-seeded with the point farthest from its centroid.
        Sets: centroids_, labels_, sse_, sse_history_, n_iter_, snapshots_.
        """
        X = np.asarray(X, dtype=float)
        N, d = X.shape
        C = self._init_kmeanspp(X) if self.init == "kmeans++" else self._init_random(X)
        labels = None
        self.sse_history_ = []
        self.snapshots_ = {}
        self.n_iter_ = 0
        for it in range(1, self.max_iter + 1):
            self.n_iter_ = it
            new_labels, d2 = self._assign(X, C)                  # assignment step
            self.sse_history_.append(float(d2.sum()))
            changed = N if labels is None else int((new_labels != labels).sum())
            labels = new_labels

            counts = np.bincount(labels, minlength=self.k)       # update step
            Cn = np.zeros((self.k, d))
            for ch in range(d):
                Cn[:, ch] = np.bincount(labels, weights=X[:, ch], minlength=self.k)
            nz = counts > 0
            Cn[nz] /= counts[nz][:, None]
            empty = np.where(~nz)[0]
            if len(empty) > 0:                                   # re-seed empty clusters
                far = np.argsort(-d2)[:len(empty)]
                Cn[empty] = X[far]
            C = Cn
            if it in self.snapshot_iters:
                self.snapshots_[it] = (C.copy(), labels.copy())
            if changed < self.tol * N:
                break
        labels, d2 = self._assign(X, C)                          # final labels + SSE
        self.sse_history_.append(float(d2.sum()))
        self.snapshots_["final"] = (C.copy(), labels.copy())
        self.centroids_ = C
        self.labels_ = labels
        self.sse_ = float(d2.sum())
        self.sse_history_ = np.array(self.sse_history_)
        return self

    def predict(self, X):
        labels, _ = self._assign(np.asarray(X, dtype=float), self.centroids_)
        return labels

    def quantize(self, img):
        """Replace every pixel by its nearest centroid colour (img: H,W,3 in [0,1])."""
        labels = self.predict(img.reshape(-1, 3))
        return np.clip(self.centroids_[labels].reshape(img.shape), 0, 1)


# ----------------------------------------------------------------------
# DBSCAN
# ----------------------------------------------------------------------

CORE, BORDER, NOISE = 0, 1, 2


class DBSCAN:
    def __init__(self, eps, min_pts, chunk=1024):
        self.eps = eps
        self.min_pts = min_pts
        self.chunk = chunk

    def _neighbours(self, X):
        """eps-neighbourhood size of every point (the point itself counts), computed in chunks
        so that the full n x n distance matrix is never stored."""
        n = len(X)
        cnt = np.empty(n, dtype=int)
        for s in range(0, n, self.chunk):
            cnt[s:s + self.chunk] = (sq_dists(X[s:s + self.chunk], X) <= self.eps ** 2).sum(1)
        return cnt

    def fit(self, X):
        """Sets labels_ (-1 = noise, 0.. = cluster id) and types_ (CORE / BORDER / NOISE)."""
        X = np.asarray(X, dtype=float)
        n = len(X)
        core = self._neighbours(X) >= self.min_pts
        labels = np.full(n, -1, dtype=int)
        cid = 0
        for i in np.where(core)[0]:
            if labels[i] != -1:
                continue
            labels[i] = cid
            queue = [i]
            while queue:
                p = queue.pop()
                nb = np.where(sq_dists(X[p:p + 1], X)[0] <= self.eps ** 2)[0]
                nb = nb[labels[nb] == -1]                 # not yet in any cluster
                labels[nb] = cid
                queue.extend(nb[core[nb]].tolist())       # only core points keep expanding
            cid += 1
        types = np.full(n, NOISE, dtype=int)
        types[labels >= 0] = BORDER
        types[core] = CORE
        self.labels_, self.types_, self.n_clusters_ = labels, types, cid
        return self


def k_distance(X, k, chunk=1024):
    """Sorted (ascending) distance of every point to its k-th nearest neighbour (self = 1st)."""
    n = len(X)
    out = np.empty(n)
    for s in range(0, n, chunk):
        d2 = sq_dists(X[s:s + chunk], X)
        out[s:s + chunk] = np.partition(d2, k - 1, axis=1)[:, k - 1]
    return np.sort(np.sqrt(out))


def elbow_index(y):
    """Elbow of an increasing curve = point farthest below the chord joining its end points."""
    y = np.asarray(y, dtype=float)
    x = np.linspace(0, 1, len(y))
    yn = (y - y[0]) / (y[-1] - y[0] + 1e-12)
    return int(np.argmax(x - yn))


def choose_eps(X, min_pts, ax=None, title=""):
    """Pick eps at the elbow of the k-distance plot (k = min_pts); optionally draw the plot."""
    kd = k_distance(X, min_pts)
    i = elbow_index(kd)
    eps = float(kd[i])
    if ax is not None:
        ax.plot(kd)
        ax.axhline(eps, color="r", ls="--", label=f"eps = {eps:.3f}")
        ax.plot([i], [eps], "ro")
        ax.set_xlabel("points sorted by distance")
        ax.set_ylabel(f"distance to {min_pts}-th nearest neighbour")
        ax.set_title(title or "k-distance plot")
        ax.legend()
        ax.grid(alpha=.3)
    return eps


def dbscan_image(img_small, labels):
    """Colour each cluster with the mean colour of its pixels; noise pixels are black."""
    flat = img_small.reshape(-1, 3)
    out = np.zeros_like(flat)
    for c in np.unique(labels):
        if c >= 0:
            out[labels == c] = flat[labels == c].mean(0)
    return np.clip(out, 0, 1).reshape(img_small.shape)


# ----------------------------------------------------------------------
# Toy data
# ----------------------------------------------------------------------

def make_rings(n=800, seed=0):
    """Two concentric rings (radius 1 and 3), n points in total. Returns X, y."""
    rng = np.random.default_rng(seed)
    t = rng.uniform(0, 2 * np.pi, n)
    y = (np.arange(n) >= n // 2).astype(int)
    r = np.where(y == 0, 1.0, 3.0) + rng.normal(0, 0.07, n)
    return np.c_[r * np.cos(t), r * np.sin(t)], y


def make_blobs_outliers(n=600, seed=0):
    """Three Gaussian blobs + 5% uniform random outliers (label -1), n points in total."""
    rng = np.random.default_rng(seed)
    n_out = int(0.05 * n)
    per = (n - n_out) // 3
    centres = np.array([[0, 0], [5, 0], [2.5, 4.5]])
    X = np.vstack([c + rng.normal(0, 0.5, (per, 2)) for c in centres])
    y = np.repeat([0, 1, 2], per)
    out = rng.uniform([-3, -3], [8, 8], (n - 3 * per, 2))
    return np.vstack([X, out]), np.r_[y, np.full(len(out), -1)]


def purity(pred, true):
    """Share of clustered (non-noise) points lying in the majority true class of their cluster."""
    m = pred >= 0
    if m.sum() == 0:
        return 0.0
    good = 0
    for c in np.unique(pred[m]):
        t = true[pred == c]
        good += np.bincount(t - t.min()).max()
    return good / m.sum()


# ----------------------------------------------------------------------
# Experiments
# ----------------------------------------------------------------------

def save(fig, out, name):
    """Save a figure."""
    fig.tight_layout()
    fig.savefig(os.path.join(out, name), dpi=130)
    plt.close(fig)


def part_b_init(img, out, k=8, runs=5):
    """Q1.2: random vs K-Means++ over `runs` seeds. Saves + returns the table rows."""
    X = img.reshape(-1, 3)
    rows = []
    for s in range(runs):
        r = KMeans(k, "random", seed=s).fit(X)
        p = KMeans(k, "kmeans++", seed=s).fit(X)
        rows.append([s, f"{r.sse_:.2f}", r.n_iter_, f"{p.sse_:.2f}", p.n_iter_])
    mean = ["mean"]
    for col in (1, 2, 3, 4):
        mean.append(f"{np.mean([float(r[col]) for r in rows]):.2f}")
    rows.append(mean)
    hdr = ["seed", "random SSE", "random iters", "K-Means++ SSE", "K-Means++ iters"]
    table_png(hdr, rows, os.path.join(out, "q1_2_init_table.png"), f"K={k}: random vs K-Means++")
    print(f"[Q1.2] K={k}")
    print("  " + " | ".join(hdr))
    for r in rows:
        print("  " + " | ".join(map(str, r)))
    return rows


def part_c_convergence(img, out, name, k=8):
    """Q1.3: quantized image after iterations 1, 2, 5, final + SSE-vs-iteration curve."""
    km = KMeans(k, "kmeans++", seed=0, snapshot_iters=(1, 2, 5)).fit(img.reshape(-1, 3))
    shots = [(f"iteration {i}", km.snapshots_[i]) for i in (1, 2, 5) if i in km.snapshots_]
    shots.append((f"final (iteration {km.n_iter_})", km.snapshots_["final"]))
    fig, axs = plt.subplots(1, len(shots) + 1, figsize=(3.2 * (len(shots) + 1), 3.4))
    axs[0].imshow(img); axs[0].set_title("original")
    for ax, (t, (C, l)) in zip(axs[1:], shots):
        ax.imshow(np.clip(C[l].reshape(img.shape), 0, 1)); ax.set_title(t)
    for ax in axs:
        ax.axis("off")
    save(fig, out, f"{name}_q1_3_convergence.png")

    h = km.sse_history_
    ok = bool(np.all(np.diff(h) <= 1e-9 * h[0]))
    fig, ax = plt.subplots(figsize=(5, 3.5))
    ax.plot(np.arange(1, len(h) + 1), h, "o-")
    ax.set_xlabel("iteration (last point = final)"); ax.set_ylabel("SSE")
    ax.set_title(f"{name}: SSE vs iteration (K={k})"); ax.grid(alpha=.3)
    save(fig, out, f"{name}_q1_3_sse.png")
    print(f"[Q1.3] {name}: {km.n_iter_} iterations, SSE {h[0]:.2f} -> {h[-1]:.2f}, never increases: {ok}")
    return ok


def part_d_choose_k(img, out, name, ks=(2, 4, 8, 16, 32)):
    """Q1.4: elbow plot, compression ratio, and quantized images for every K."""
    X = img.reshape(-1, 3)
    n = len(X)
    sses, crs, ims = [], [], []
    for k in ks:
        km = KMeans(k, "kmeans++", seed=0).fit(X)
        sses.append(km.sse_)
        crs.append(compression_ratio(k, n))
        ims.append(np.clip(km.centroids_[km.labels_].reshape(img.shape), 0, 1))
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.5))
    for ax, y, lab, mk in ((axs[0], sses, "final SSE", "o-"), (axs[1], crs, "compression ratio", "s-")):
        ax.plot(ks, y, mk); ax.set_xscale("log", base=2)
        ax.set_xticks(ks); ax.set_xticklabels(ks)
        ax.set_xlabel("K"); ax.set_ylabel(lab); ax.grid(alpha=.3)
    axs[0].set_title("Elbow plot"); axs[1].set_title("Compression ratio")
    fig.suptitle(name)
    save(fig, out, f"{name}_q1_4_elbow_cr.png")
    fig, axs = plt.subplots(1, len(ks) + 1, figsize=(3.1 * (len(ks) + 1), 3.4))
    axs[0].imshow(img); axs[0].set_title("original")
    for ax, k, im in zip(axs[1:], ks, ims):
        ax.imshow(im); ax.set_title(f"K={k}")
    for ax in axs:
        ax.axis("off")
    save(fig, out, f"{name}_q1_4_images.png")
    rows = [[k, f"{s:.2f}", f"{c:.2f}"] for k, s, c in zip(ks, sses, crs)]
    table_png(["K", "final SSE", "compression ratio"], rows,
              os.path.join(out, f"{name}_q1_4_table.png"), name)
    print(f"[Q1.4] {name}: K | SSE | CR")
    for r in rows:
        print("  " + " | ".join(map(str, r)))
    return rows


def part_e_dbscan(img, out, name, min_pts=6):
    """Q1.5: DBSCAN on a <=80x80 downsample with eps from the k-distance elbow. Returns eps."""
    small = downsample(img, 80)
    X = image_features(small)
    fig, axs = plt.subplots(1, 3, figsize=(12, 3.8))
    eps = choose_eps(X, min_pts, axs[0], f"k-distance plot (k={min_pts})")
    t0 = time.time()
    db = DBSCAN(eps, min_pts).fit(X)
    dt = time.time() - t0
    axs[1].imshow(small); axs[1].set_title(f"downsampled {small.shape[1]}x{small.shape[0]}")
    axs[2].imshow(dbscan_image(small, db.labels_))
    noise = 100 * np.mean(db.labels_ == -1)
    axs[2].set_title(f"DBSCAN eps={eps:.3f}, minPts={min_pts}\n{db.n_clusters_} clusters, {noise:.1f}% noise (black)")
    axs[1].axis("off"); axs[2].axis("off")
    fig.suptitle(name)
    save(fig, out, f"{name}_q1_5_dbscan.png")
    t = db.types_
    print(f"[Q1.5] {name}: eps={eps:.4f}, minPts={min_pts}, clusters={db.n_clusters_}, "
          f"core={np.sum(t == CORE)}, border={np.sum(t == BORDER)}, noise={np.sum(t == NOISE)} "
          f"({noise:.1f}%), time={dt:.2f}s")
    return eps


def part_f_shapes(out):
    """Q1.6(a): K-Means vs DBSCAN on rings and blobs+outliers. Returns summary rows."""
    sets = {"rings": (make_rings(), 2, 0.4, 5),
            "blobs+outliers": (make_blobs_outliers(), 3, 0.45, 6)}
    fig, axs = plt.subplots(2, 2, figsize=(8, 7))
    rows = []
    for i, (nm, ((X, y), k, eps, mp)) in enumerate(sets.items()):
        t0 = time.time(); km = KMeans(k, "kmeans++", seed=0).fit(X); tk = time.time() - t0
        t0 = time.time(); db = DBSCAN(eps, mp).fit(X); td = time.time() - t0
        lab = db.labels_
        axs[i, 0].scatter(X[:, 0], X[:, 1], c=km.labels_, cmap="tab10", s=8)
        axs[i, 0].set_title(f"{nm}: K-Means (K={k})")
        axs[i, 1].scatter(X[lab >= 0, 0], X[lab >= 0, 1], c=lab[lab >= 0], cmap="tab10", s=8)
        axs[i, 1].scatter(X[lab < 0, 0], X[lab < 0, 1], c="k", marker="x", s=15)
        axs[i, 1].set_title(f"{nm}: DBSCAN (eps={eps}, minPts={mp})")
        for a in axs[i]:
            a.set_aspect("equal"); a.grid(alpha=.3)
        rows.append(["(a) shapes", nm, f"K-Means K={k}", k, "0.0", f"{tk:.3f}",
                     f"purity {purity(km.labels_, y):.2f}"])
        rows.append(["(a) shapes", nm, f"DBSCAN eps={eps}", db.n_clusters_,
                     f"{100 * np.mean(lab == -1):.1f}", f"{td:.3f}", f"purity {purity(lab, y):.2f}"])
    save(fig, out, "q1_6a_shapes.png")
    return rows


def part_f_images(img, out, name, k, lam=0.5):
    """Q1.6(b): K-Means vs DBSCAN with RGB and (R,G,B,lam*x,lam*y) features. Returns rows."""
    small = downsample(img, 80)
    rows = []
    fig, axs = plt.subplots(1, 5, figsize=(16, 4.3))
    axs[0].imshow(small); axs[0].set_title(f"{name} ({small.shape[1]}x{small.shape[0]})")
    col = 1
    for fn, F in (("RGB", image_features(small)), (f"RGB+xy (lam={lam})", image_features(small, lam))):
        mp = 2 * F.shape[1]
        t0 = time.time(); km = KMeans(k, "kmeans++", seed=0).fit(F); tk = time.time() - t0
        eps = choose_eps(F, mp)
        t0 = time.time(); db = DBSCAN(eps, mp).fit(F); td = time.time() - t0
        axs[col].imshow(np.clip(km.centroids_[km.labels_][:, :3].reshape(small.shape), 0, 1))
        axs[col].set_title(f"K-Means K={k}\n{fn}")
        axs[col + 1].imshow(dbscan_image(small, db.labels_))
        axs[col + 1].set_title(f"DBSCAN eps={eps:.3f}, minPts={mp}\n{fn}: {db.n_clusters_} cl., "
                               f"{100 * np.mean(db.labels_ == -1):.0f}% noise")
        rows.append(["(b) images", f"{name} {fn}", f"K-Means K={k}", k, "0.0", f"{tk:.3f}", ""])
        rows.append(["(b) images", f"{name} {fn}", f"DBSCAN eps={eps:.3f}", db.n_clusters_,
                     f"{100 * np.mean(db.labels_ == -1):.1f}", f"{td:.3f}", ""])
        col += 2
    for ax in axs:
        ax.axis("off")
    save(fig, out, f"{name}_q1_6b_images.png")
    return rows


def part_f_sensitivity(img, name, k, eps, min_pts=6):
    """Q1.6(c): eps +-30% and K +-2 -> #clusters, noise %, running time. Returns rows."""
    F = image_features(downsample(img, 80))
    rows = []
    for f in (0.7, 1.0, 1.3):
        t0 = time.time(); db = DBSCAN(eps * f, min_pts).fit(F); dt = time.time() - t0
        rows.append(["(c) sensitivity", name, f"DBSCAN eps={eps * f:.3f} ({int(f * 100)}%)",
                     db.n_clusters_, f"{100 * np.mean(db.labels_ == -1):.1f}", f"{dt:.3f}", ""])
    for kk in (k - 2, k, k + 2):
        t0 = time.time(); km = KMeans(kk, "kmeans++", seed=0).fit(F); dt = time.time() - t0
        rows.append(["(c) sensitivity", name, f"K-Means K={kk}", kk, "0.0", f"{dt:.3f}", ""])
    return rows


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", default="images")
    parser.add_argument("--out", default="out/q1")
    parser.add_argument("--k", type=int, default=16)
    parser.add_argument("--k_map", default="",
                        help='per-image K overrides for Q1.6, e.g. "sample2=8,sample3=8"')
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)

    paths = sorted(p for ext in ("jpg", "jpeg", "png")
                   for p in glob.glob(os.path.join(args.images, "**", f"*.{ext}"), recursive=True)
                   if "MACOSX" not in p and not os.path.basename(p).startswith("._"))
    if not paths:
        raise SystemExit(f"No images found in '{args.images}'")
    names = [os.path.splitext(os.path.basename(p))[0] for p in paths]
    imgs = [load_image(p) for p in paths]

    eps_of = {}
    for name, img in zip(names, imgs):
        print(f"\n===== {name}: {img.shape[1]}x{img.shape[0]} =====")
        sub = os.path.join(args.out, name)
        os.makedirs(sub, exist_ok=True)
        part_b_init(img, sub, k=8, runs=5)              # Q1.2
        part_c_convergence(img, args.out, name, k=8)    # Q1.3
        part_d_choose_k(img, args.out, name)            # Q1.4
        eps_of[name] = part_e_dbscan(img, args.out, name)   # Q1.5

    # Q1.6  (K can differ per image: --k_map "sample2=8")
    k_of = {n: args.k for n in names}
    for item in filter(None, args.k_map.split(",")):
        n, v = item.split("=")
        k_of[n.strip()] = int(v)
    print("K used in Q1.6:", {n: k_of[n] for n in names[:2]})
    summary = part_f_shapes(args.out)
    for name, img in list(zip(names, imgs))[:2]:
        summary += part_f_images(img, args.out, name, k_of[name])
    summary += part_f_sensitivity(imgs[0], names[0], k_of[names[0]], eps_of[names[0]])
    hdr = ["experiment", "data", "method", "#clusters", "noise %", "time (s)", "note"]
    table_png(hdr, summary, os.path.join(args.out, "q1_6_summary_table.png"),
              "K-Means vs DBSCAN summary", col_w=2.0)
    print("\n[Q1.6] summary table")
    print(" | ".join(hdr))
    for r in summary:
        print(" | ".join(map(str, r)))
    print("\nDone. Figures saved in", args.out)


if __name__ == "__main__":
    main()