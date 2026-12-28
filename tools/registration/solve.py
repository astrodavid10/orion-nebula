"""Step 2: fit every layer to the sky and write the result into the app.

    python tools/registration/solve.py WORKDIR

Each layer gets the best shift, rotation and scale (written to its ImageSet in
public/orion.wtml) and a smooth map of what is left (src/data/registration.json,
applied by src/registration.ts). Layers are chained so they agree with each
other as well as with Gaia: long-wave NIRCam and Roman to Gaia; short-wave
NIRCam to Gaia and long-wave; Hubble to Gaia, long-wave and Roman; Spitzer to
Gaia and Hubble. MIRI shows too few stars and is only shifted, on to NIRCam.

Gaia positions are carried to each image's date relative to the cluster's own
motion, so the Orion stars line up between 2004 and 2026 even though the whole
cluster has drifted by about 0.03" in that time.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from astropy.table import Table
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.optimize import curve_fit, least_squares
from scipy.sparse import csr_matrix, diags, identity
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

import geometry
from geometry import RAD, ROOT, WTML, from_plane, to_plane
from measure import SETS, region

EPOCH = {"sw": 2022.75, "lw": 2022.75, "hst": 2004.9, "sp": 2005.5, "ro": 2026.8, "har": 2019}
TILES = {
    "hst": ["cosmicds-data/heic0601a/"],
    "sw": ["10_jwst/orion_nircam_sw/"],
    "lw": ["10_jwst/orion_nircam_lw/"],
    "sp": ["Spitzer-ssc2006-21a1L"],
    "ro": ["cosmicds-data/orionnebula/", "cosmicds-data/orionnebulacontrast/"],
    "har": ["7_year_orion/"],
}


def spread(dx, dy):
    return 1.4826 * np.median(np.abs(np.r_[dx, dy]))


def match(xa, ya, xb, yb, radius):
    """Mutual nearest neighbours within radius: indices into a and b."""
    d, i = cKDTree(np.c_[xb, yb]).query(np.c_[xa, ya], distance_upper_bound=radius)
    _, j = cKDTree(np.c_[xa, ya]).query(np.c_[xb, yb], distance_upper_bound=radius)
    a = np.flatnonzero(np.isfinite(d))
    a = a[j[i[a]] == a]
    return a, i[a]


def smooth(x, y, dx, dy, weight, h, nmin=10):
    """Robust local-linear regression with a gaussian kernel of width h."""
    tree, val = cKDTree(np.c_[x, y]), np.c_[dx, dy]

    def f(px, py):
        px, py = np.asarray(px, float), np.asarray(py, float)
        out = np.zeros((len(px), 2))
        far = tree.query(np.c_[px, py], k=min(nmin + 1, len(x)))[0][:, -1]
        for i, hh in enumerate(np.maximum(h, far / 1.5)):
            j = np.array(tree.query_ball_point((px[i], py[i]), 3 * hh))
            u, v = (x[j] - px[i]) / hh, (y[j] - py[i]) / hh
            k, rw, a = weight[j] * np.exp(-(u * u + v * v) / 2), np.ones(len(j)), np.c_[np.ones(len(j)), u, v]
            for _ in range(6):
                w = (k * rw)[:, None]
                c = np.linalg.solve((a * w).T @ a + np.diag([0, .15, .15]) * w.sum(), (a * w).T @ val[j])
                e = np.hypot(*(val[j] - a @ c).T)
                s = max(np.sqrt(np.average(np.minimum(e, 3 * np.median(e)) ** 2, weights=k) / 2), 1e-4)
                rw = 1 / (1 + (e / (2.5 * s)) ** 4)
            out[i] = c[0]
        return out[:, 0], out[:, 1]
    return f


class Grid:
    """A function sampled at tile corners, as the app stores it (native px)."""

    def __init__(self, f, step, x0, y0, nx, ny):
        self.step, self.x0, self.y0 = step, x0, y0
        gx, gy = np.meshgrid(np.arange(x0, x0 + nx), np.arange(y0, y0 + ny))
        self.dx, self.dy = (np.reshape(v, gx.shape) for v in f(gx.ravel() * float(step), gy.ravel() * float(step)))

    @classmethod
    def around(cls, f, step, x, y):
        x0, y0 = max(0, int(x.min() // step) - 1), max(0, int(y.min() // step) - 1)
        return cls(f, step, x0, y0, int(x.max() // step) + 3 - x0, int(y.max() // step) + 3 - y0)

    def __call__(self, x, y):
        i = np.clip(np.asarray(x) / self.step - self.x0, 0, self.dx.shape[1] - 1)
        j = np.clip(np.asarray(y) / self.step - self.y0, 0, self.dx.shape[0] - 1)
        return map_coordinates(self.dx, [j, i], order=1), map_coordinates(self.dy, [j, i], order=1)

    def fit(self, x, y, dx, dy, hold, scale):
        """Adjust the values so that interpolating between them, as the app
        does, meets the stars best. hold: pull towards the present values."""
        ny, nx = self.dx.shape
        u, v = x / self.step - self.x0, y / self.step - self.y0
        k = (u >= 0) & (v >= 0) & (u < nx - 1) & (v < ny - 1)
        i, j, off = u[k].astype(int), v[k].astype(int), np.c_[dx, dy][k]
        u, v, m = u[k] - i, v[k] - j, k.sum()
        a = csr_matrix((np.r_[(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v],
                        (np.tile(np.arange(m), 4), np.r_[j * nx + i, j * nx + i + 1, (j + 1) * nx + i, (j + 1) * nx + i + 1])),
                       (m, nx * ny))
        first, w = np.c_[self.dx.ravel(), self.dy.ravel()], np.ones(m)
        for _ in range(10):
            q = spsolve((a.T @ diags(w) @ a + hold * identity(nx * ny)).tocsc(), a.T @ (w[:, None] * off) + hold * first)
            w = 1 / (1 + (np.hypot(*(a @ q - off).T) / scale) ** 4)
        self.dx, self.dy = q[:, 0].reshape(ny, nx), q[:, 1].reshape(ny, nx)

    def export(self, im, unit):
        k = im.deg_per_px * 3.6e6 / unit
        return {"cells": 256 * 2 ** im.level // self.step, "x0": self.x0, "y0": self.y0,
                "nx": self.dx.shape[1], "ny": self.dx.shape[0], "unit": unit,
                "dx": [int(round(v)) for v in (self.dx * k).ravel()],
                "dy": [int(round(v)) for v in (-self.dy * k).ravel()]}


class Solver:
    def __init__(self, work):
        self.work, self.set, self.grid = Path(work), dict(SETS), {}
        col = lambda t, c: np.asarray(np.ma.filled(t[c], np.nan), float)  # noqa: E731
        t = Table.read(self.work / "gaia_deep.fits")
        t = t[(col(t, "phot_g_mean_mag") < 19.5) & (col(t, "ra_error") < .3) & np.isfinite(col(t, "pmra"))]
        self.e, self.n = to_plane(col(t, "ra"), col(t, "dec"))
        self.pm = np.c_[col(t, "pmra"), col(t, "pmdec")]
        member = (np.hypot(self.e, self.n) < 900) & (np.abs(col(t, "parallax") - 2.5) < .4)
        self.pm -= np.median(self.pm[member & (col(t, "phot_g_mean_mag") < 17)], 0)

    def stars(self, k, ellipticity=.2):
        d = np.load(self.work / f"det_{k}.npy")
        return d[d[:, 3] < ellipticity]

    def gaia(self, k):
        dt = (EPOCH[k] - 2016) / 1000
        return self.e + self.pm[:, 0] * dt, self.n + self.pm[:, 1] * dt

    def plane(self, k, ellipticity=.2):
        """Corrected star positions of a solved layer."""
        d = self.stars(k, ellipticity)
        dx, dy = self.grid[k](d[:, 0], d[:, 1])
        return self.set[k].to_plane(d[:, 0] + dx, d[:, 1] + dy)

    def place(self, k, ellipticity=.2, radius=.4):
        """Best CenterX/CenterY/Rotation/BaseDegreesPerTile against Gaia."""
        d, (gx, gy), im = self.stars(k, ellipticity), self.gaia(k), self.set[k]
        x, y = im.to_plane(d[:, 0], d[:, 1])
        a, b = match(x, y, gx, gy, 1.)
        off = np.c_[gx[b] - x[a], gy[b] - y[a]]
        near = np.hypot(*(off - np.median(off, 0)).T) < radius
        a, b = a[near], b[near]
        ok, p = np.ones(len(a), bool), np.zeros(4)

        def moved(p):
            return im.moved(cx=im.cx + p[0] / 3600, cy=im.cy + p[1] / 3600,
                            rot=im.rot + p[2] / 1000, base=im.base * (1 + p[3] * 1e-5))

        def resid(p, m):
            x, y = moved(p).to_plane(d[a[m], 0], d[a[m], 1])
            return x - gx[b[m]], y - gy[b[m]]
        for _ in range(8):
            p = least_squares(lambda p: 50 * np.r_[resid(p, ok)], p, loss="soft_l1").x
            r = resid(p, slice(None))
            ok = np.hypot(*r) < 4 * spread(r[0][ok], r[1][ok])
        self.set[k] = moved(p)

    def warp(self, k, refs, h, step, ellipticity=.2, trend=None):
        """Map what is left. refs: (east, north, sigma in mas, match radius)."""
        d, im = self.stars(k, ellipticity), self.set[k]
        tx, ty = trend(d[:, 0], d[:, 1]) if trend else (0 * d[:, 0], 0 * d[:, 0])
        x, y = im.to_plane(d[:, 0] + tx, d[:, 1] + ty)
        px, py, dx, dy, w, src = [], [], [], [], [], []
        for n, (rx, ry, sigma, radius) in enumerate(refs):
            a, b = match(x, y, rx, ry, radius)
            qx, qy = im.from_plane(rx[b], ry[b])
            for lst, v in ((px, d[a, 0]), (py, d[a, 1]), (dx, qx - d[a, 0] - tx[a]), (dy, qy - d[a, 1] - ty[a]),
                           (w, np.full(len(a), 1 / sigma ** 2)), (src, np.full(len(a), n))):
                lst.append(v)
        px, py, dx, dy, w, src = map(np.concatenate, (px, py, dx, dy, w, src))
        rest = smooth(px, py, dx, dy, w, h / im.scale)

        def total(x, y):
            a, b = rest(x, y)
            return (a + trend(x, y)[0], b + trend(x, y)[1]) if trend else (a, b)
        every = self.stars(k, .5)
        self.grid[k] = g = Grid.around(total, step, every[:, 0], every[:, 1])
        gx, gy = g(px, py)
        if trend:
            gx, gy = gx - trend(px, py)[0], gy - trend(px, py)[1]
        for n in range(len(refs)):
            q = src == n
            print(f"  {k} against reference {n}: {q.sum()} stars, "
                  f"{spread(dx[q] - gx[q], dy[q] - gy[q]) * im.scale * 1000:.0f} mas scatter")

    def roman(self):
        """Roman's tangent point is 0.8 degrees off centre: a quadratic term."""
        self.place("ro")
        im, d, (gx, gy) = self.set["ro"], self.stars("ro"), self.gaia("ro")
        a, b = match(*im.to_plane(d[:, 0], d[:, 1]), gx, gy, .5)
        qx, qy = im.from_plane(gx[b], gy[b])
        half, ok = 128 * 2 ** im.level, np.ones(len(a), bool)

        def terms(x, y):
            u, v = (x - half) / half, (y - half) / half
            return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], -1)
        m, val = terms(d[a, 0], d[a, 1]), np.c_[qx - d[a, 0], qy - d[a, 1]]
        for _ in range(12):
            c = np.linalg.lstsq(m[ok], val[ok], rcond=None)[0]
            r = (val - m @ c).T
            ok = np.hypot(*r) < 3.6 * spread(r[0][ok], r[1][ok])
        self.warp("ro", [(gx, gy, 10, .08)], 150, 1024,
                  trend=lambda x, y: tuple((terms(np.asarray(x, float), np.asarray(y, float)) @ c).T))

    def miri(self):
        """Shift MIRI on to NIRCam by its clear stars (blue and green agree
        to 0.07"; their mean is used)."""
        im, (e, n) = self.set["miri"], self.plane("lw", .3)
        yy, xx = np.mgrid[-22:23, -22:23]

        def model(_, a, x0, y0, w, b, c, d, e, f, g):
            x, y = xx.ravel(), yy.ravel()
            return (a * np.exp(-((x - x0) ** 2 + (y - y0) ** 2) / 2 / w / w)
                    + b + c * x + d * y + e * x * x + f * y * y + g * x * y)
        found = []
        for x, y in zip(*im.from_plane(e, n)):
            ix, iy = int(x), int(y)
            if not (250 < x < 1800 and 250 < y < 1800):
                continue
            box, shift = region(self.work, "miri", ix - 22, iy - 22, ix + 23, iy + 23), []
            if box[..., 3].min() == 0:
                continue
            for ch in (1, 2):
                img = box[..., ch].ravel().astype(float)
                try:
                    p = curve_fit(model, None, img, [50, x - .5 - ix, y - .5 - iy, 4, np.median(img), 0, 0, 0, 0, 0])[0]
                except RuntimeError:
                    break
                if p[0] < 20 or not 3 < abs(p[3]) < 7:
                    break
                shift.append((p[1] - (x - .5 - ix), p[2] - (y - .5 - iy)))
            if len(shift) == 2 and np.hypot(*np.mean(shift, 0)) < 8:
                found.append(np.mean(shift, 0))
        dx, dy = np.median(found, 0)
        print(f"  miri: {len(found)} stars, shift {np.hypot(dx, dy) * im.scale * 1000:.0f} mas")
        mid = 128 * 2 ** im.level
        want = im.to_plane(mid, mid)
        for _ in range(5):
            got = im.to_plane(mid + dx, mid + dy)
            im = im.moved(cx=im.cx + (want[0] - got[0]) / 3600 / np.cos(im.cy * RAD), cy=im.cy + (want[1] - got[1]) / 3600)
        self.set["miri"] = im

    def harbison(self):
        """Keep the 2023 placement; undo the panel stitching (up to minutes of
        arc). Coarse offsets come from a vote of star pairs per field, so that
        no field can lock on to the wrong neighbours."""
        im = self.set["har"]
        s = im.scale

        def load(name):
            t = Table.read(self.work / f"gaia_{name}.fits")
            c = {q: np.nan_to_num(np.asarray(np.ma.filled(t[q], 0), float)) for q in t.colnames}
            dt = (EPOCH["har"] - 2016) / 3.6e6
            x, y = im.to_px(c["ra"] + c["pmra"] * dt / np.cos(c["dec"] * RAD), c["dec"] + c["pmdec"] * dt)
            return x * s, y * s, c["phot_g_mean_mag"]
        gx, gy, mag = load("wide")
        d = self.stars("har6", .35)
        d = d[d[:, 2] > 25]
        x, y, flux = d[:, 0] * 4 * s, d[:, 1] * 4 * s, d[:, 2]
        size = 65536 * s

        def vote(fit, cell, reach):
            """Offset of each field from pairs of its brightest stars, on top of
            fit; fields that disagree with their neighbours are dropped."""
            dx, dy = fit(x, y)
            cx, cy, out = x + dx, y + dy, []
            for j in np.arange(cell / 2, size, cell / 2):
                for i in np.arange(cell / 2, size, cell / 2):
                    a = np.flatnonzero((np.abs(x - i) < cell / 2) & (np.abs(y - j) < cell / 2))
                    if len(a) < 30:
                        continue
                    a = a[np.argsort(-flux[a])[:150]]
                    mx, my = np.median(dx[a]), np.median(dy[a])
                    far = cell / 2 + reach
                    g = np.flatnonzero((np.abs(gx - i - mx) < far) & (np.abs(gy - j - my) < far))
                    if len(g) < 12:
                        continue
                    g = g[np.argsort(mag[g])[:45]]
                    h = np.histogram2d((gx[g][:, None] - cx[a]).ravel(), (gy[g][:, None] - cy[a]).ravel(),
                                       bins=int(reach / 2), range=[[-reach, reach]] * 2)[0]
                    h = gaussian_filter(h, 1.6)
                    kx, ky = np.unravel_index(h.argmax(), h.shape)
                    peak = h[kx, ky]
                    h[max(0, kx - 8):kx + 9, max(0, ky - 8):ky + 9] = 0
                    if peak > 1.4 * h.max():
                        out.append((i, j, mx + 4 * kx + 2 - reach, my + 4 * ky + 2 - reach))
            v = np.array(out)
            tree, ok = cKDTree(v[:, :2]), []
            for q in range(len(v)):
                near = [m for m in tree.query_ball_point(v[q, :2], cell * 1.1) if m != q]
                ok.append(len(near) >= 2 and np.hypot(*(np.median(v[near, 2:], 0) - v[q, 2:])) < 60)
            return v[ok]

        def table(f, px, py):
            """Sample f on a grid for speed, near its stars only."""
            tree = cKDTree(np.c_[px, py])

            def g(a, b):
                near = tree.query(np.c_[a, b])[0] < 9000
                out = np.zeros((2, len(a)))
                out[:, near] = f(a[near], b[near])
                return out
            return Grid(g, size / 256, 0, 0, 257, 257)
        # The southern edge is bent by up to 330": look wide, then refine.
        fit = lambda a, b: (0 * a, 0 * b)  # noqa: E731
        for cell, reach in ((5400., 600), (4500., 200), (3600., 100)):
            v = vote(fit, cell, reach)
            fit = table(smooth(*v.T, np.ones(len(v)), .6 * cell, nmin=6), v[:, 0], v[:, 1])
        for limit, bright, radius, h in ((8.5, 150, 22, 3600), (9.2, 100, 14, 2400), (9.8, 50, 10, 1500),
                                         (10.5, 30, 7, 1100), (10.8, 25, 6, 850)):
            m, b = mag < limit, flux > bright
            dx, dy = fit(x[b], y[b])
            i, j = match(x[b] + dx, y[b] + dy, gx[m], gy[m], radius)
            sx, sy = x[b][i], y[b][i]
            dx, dy = gx[m][j] - sx, gy[m][j] - sy
            r = np.hypot(*(np.c_[dx, dy].T - smooth(sx, sy, dx, dy, np.ones(len(sx)), h)(sx, sy)))
            k = r < max(3 * np.median(r), 1.5)
            sx, sy, dx, dy = sx[k], sy[k], dx[k], dy[k]
            fit = table(smooth(sx, sy, dx, dy, np.ones(len(sx)), h), sx, sy)
        wide = Grid.around(smooth(sx / s, sy / s, dx / s, dy / s, np.ones(len(sx)), 900 / s, 12), 512, sx / s, sy / s)

        # Full-depth stars round M42, where it shows beside the sharp images.
        gx, gy, mag = (v / k for v, k in zip(load("m42"), (s, s, 1)))
        d = self.stars("har", .3)
        d = d[d[:, 2] > 20]
        near = wide
        for limit, radius in ((12, 8), (13.5, 5)):
            m = mag < limit
            dx, dy = near(d[:, 0], d[:, 1])
            i, j = match(d[:, 0] + dx, d[:, 1] + dy, gx[m], gy[m], radius / s)
            sx, sy, dx, dy = d[i, 0], d[i, 1], gx[m][j] - d[i, 0], gy[m][j] - d[i, 1]
            r = np.hypot(*(np.c_[dx, dy].T - smooth(sx, sy, dx, dy, np.ones(len(sx)), 600 / s, 12)(sx, sy)))
            k = r < 3 * np.median(r)
            fine = smooth(sx[k], sy[k], dx[k], dy[k], np.ones(k.sum()), 420 / s, 12)
        # Where two panels join, a whole strip of stars jumps by 2" to 5". So
        # now all stars, each kept if it agrees with two of its neighbours.
        d, m = self.stars("har", .3), mag < 17.3
        for radius in (8, 6, 6):
            dx, dy = fine(d[:, 0], d[:, 1])
            i, j = match(d[:, 0] + dx, d[:, 1] + dy, gx[m], gy[m], radius / s)
            sx, sy, dx, dy = d[i, 0], d[i, 1], gx[m][j] - d[i, 0], gy[m][j] - d[i, 1]
            near = cKDTree(np.c_[sx, sy]).query(np.c_[sx, sy], k=9)[1][:, 1:]
            k = (np.hypot(dx[near] - dx[:, None], dy[near] - dy[:, None]) < 1.1 / s).sum(1) >= 2
            sx, sy, dx, dy = sx[k], sy[k], dx[k], dy[k]
            fine = smooth(sx, sy, dx, dy, np.ones(len(sx)), 100 / s, 4)
        cx, cy = im.to_px(83.85, -5.4)
        x0, y0, n = int(round((cx - 3072) / 512)) * 2, int(round((cy - 3072) / 512)) * 2, 24
        fine = Grid(fine, 256, x0 - 1, y0 - 1, n + 3, n + 3)
        fine.fit(sx, sy, dx, dy, .5, .6 / s)

        def blend(px, py):
            """Fades into the wide map at its rim, so the two meet exactly."""
            i, j = px / 256 - x0, py / 256 - y0
            w = np.clip(np.minimum.reduce([i, n - i, j, n - j]) / 2, 0, 1)
            w = w * w * (3 - 2 * w)
            return tuple(a * (1 - w) + b * w for a, b in zip(wide(px, py), fine(px, py)))
        self.grid["har"], self.grid["har_m42"] = wide, Grid(blend, 256, x0, y0, n + 1, n + 1)
        print(f"  har: {len(sx)} stars round M42")

    def solve(self):
        self.place("lw")
        self.warp("lw", [(*self.gaia("lw"), 10, .08)], 45, 512)
        self.place("sw")
        self.warp("sw", [(*self.gaia("sw"), 10, .08), (*self.plane("lw"), 14, .08)], 40, 1024)
        self.roman()
        self.place("hst")
        self.warp("hst", [(*self.gaia("hst"), 12, .25), (*self.plane("lw"), 24, .2), (*self.plane("ro"), 30, .2)], 32, 256)
        self.place("sp", .3, .5)
        self.warp("sp", [(*self.gaia("sp"), 40, .45), (*self.plane("hst"), 40, .4)], 75, 256, .3)
        self.miri()
        self.harbison()

    def write(self):
        out = []
        for k, tiles in TILES.items():
            grids = [(self.grid["har_m42"], 20), (self.grid["har"], 100)] if k == "har" else [(self.grid[k], 1)]
            out.append({"tiles": tiles, "grids": [g.export(self.set[k], unit) for g, unit in grids]})
        text = json.dumps(out, separators=(",", ":"))
        for a, b in (('{"tiles"', '\n{"tiles"'), ('{"cells"', '\n {"cells"'), (',"dx"', ',\n  "dx"'), (',"dy"', ',\n  "dy"')):
            text = text.replace(a, b)
        (ROOT / "src/data/registration.json").write_text(text + "\n", encoding="utf-8", newline="\n")

        wtml = WTML.read_bytes().decode("utf-8")
        for k, im in self.set.items():
            tiles = TILES.get(k, ["weic2315c/"])
            values = (("CenterX", f"{im.cx:.10f}"), ("CenterY", f"{im.cy:.10f}"),
                      ("Rotation", f"{im.rot:.8f}"), ("BaseDegreesPerTile", f"{im.base:.14f}"))

            def edit(m):
                tag = m.group(0)
                if any(t in tag.replace("{1}/", "") or t in tag for t in tiles):
                    for name, v in values:
                        tag = re.sub(rf' {name}="[^"]*"', f' {name}="{v}"', tag)
                return tag
            if k != "har6":
                wtml = re.sub(r"<ImageSet [^>]*>", edit, wtml)
        WTML.write_bytes(wtml.encode("utf-8"))


if __name__ == "__main__":
    solver = Solver(sys.argv[1])
    solver.solve()
    solver.write()
