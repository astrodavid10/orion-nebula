"""Step 1: download tiles and Gaia DR3 stars, and measure star positions.

    python tools/registration/measure.py WORKDIR

WORKDIR (outside the repo) ends up with about 2.5 GB of tiles, the star lists
det_<layer>.npy (native px, see geometry.py) and two Gaia tables. Finished
files are kept, so a stopped run can be started again.
Needs numpy, scipy, Pillow, aiohttp, astropy, astroquery.
"""
import asyncio
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, maximum_filter

import geometry

# Star size (gaussian sigma, px) in each layer.
SIGMA = {"sw": 1.6, "lw": 1.4, "hst": 1.0, "ro": 1.3, "sp": 1.8, "miri": 4.0, "har": 1.7, "har6": 1.3}
SETS = geometry.load()
# Harbison is measured twice: whole at level 6, and at full depth around M42.
SETS["har6"] = SETS["har"].moved(level=6)


def tile_path(work, k, level, x, y):
    return Path(work) / "tiles" / k.rstrip("6") / str(level) / f"{y}_{x}.png"


async def _get(session, sem, work, k, level, x, y):
    import aiohttp
    p = tile_path(work, k, level, x, y)
    if p.exists():
        return True
    url = SETS[k].url.replace("{1}", str(level)).replace("{2}", str(x)).replace("{3}", str(y))
    async with sem:
        for attempt in range(5):
            try:
                async with session.get(url) as r:
                    if r.status == 404:
                        return False
                    if r.status == 200:
                        body = await r.read()
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(body)
                        return True
            except (aiohttp.ClientError, asyncio.TimeoutError):
                pass
            await asyncio.sleep(1 + 2 * attempt)
    raise RuntimeError(f"couldn't download {url}")


def download(work, k, level, tiles):
    import aiohttp

    async def go():
        sem = asyncio.Semaphore(48)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as s:
            return await asyncio.gather(*[_get(s, sem, work, k, level, x, y) for x, y in tiles])
    return asyncio.run(go())


def occupied(work, k, level):
    """Tiles of a level holding any opaque pixel, read off a level 5 above."""
    im, top = SETS[k], max(0, level - 5)
    coarse = [(x, y) for x in range(2 ** top * (1 if im.wf == 2 else 2)) for y in range(2 ** top)]
    d, out = 2 ** (level - top), []
    for (tx, ty), ok in zip(coarse, download(work, k, top, coarse)):
        if ok:
            a = np.asarray(Image.open(tile_path(work, k, top, tx, ty)).convert("RGBA"))[..., 3] > 0
            ys, xs = np.nonzero(a.reshape(d, 256 // d, d, 256 // d).any((1, 3)))
            out += [(tx * d + int(x), ty * d + int(y)) for x, y in zip(xs, ys)]
    return out


def wanted(work, k):
    im = SETS[k]
    if k == "har":  # full depth within about 3 degrees of M42 only
        cx, cy = (int(v // 256) for v in im.to_px(83.85, -5.4))
        return [(x, y) for x in range(cx - 13, cx + 14) for y in range(cy - 13, cy + 14)]
    tiles = occupied(work, k, im.level)
    if k == "ro":  # all of Hubble's field, and a 1-in-9 sample of the rest
        hst, inside = SETS["hst"], set(occupied(work, "hst", SETS["hst"].level))

        def keep(x, y):
            hx, hy = hst.to_px(*im.to_sky((x + .5) * 256, (y + .5) * 256))
            return (int(hx // 256), int(hy // 256)) in inside or (x % 12 < 4 and y % 12 < 4)
        tiles = [t for t in tiles if keep(*t)]
    return tiles


def region(work, k, x0, y0, x1, y1):
    """RGBA pixels [y0:y1, x0:x1] in native px."""
    out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    for ty in range(y0 // 256, (y1 - 1) // 256 + 1):
        for tx in range(x0 // 256, (x1 - 1) // 256 + 1):
            p = tile_path(work, k, SETS[k].level, tx, ty)
            if tx < 0 or ty < 0 or not p.exists():
                continue
            t = np.asarray(Image.open(p).convert("RGBA"))
            a, b = max(x0, tx * 256), min(x1, tx * 256 + 256)
            c, d = max(y0, ty * 256), min(y1, ty * 256 + 256)
            out[c - y0:d - y0, a - x0:b - x0] = t[c - ty * 256:d - ty * 256, a - tx * 256:b - tx * 256]
    return out


def centroid(img, x, y, s):
    """Gaussian-windowed centroid; returns x, y and ellipticity, or None."""
    r = int(np.ceil(4 * s))
    for _ in range(12):
        ix, iy = int(round(x)), int(round(y))
        if ix < r or iy < r or ix + r >= img.shape[1] or iy + r >= img.shape[0]:
            return None
        yy, xx = np.mgrid[iy - r:iy + r + 1, ix - r:ix + r + 1]
        w = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 2 / s / s) * img[iy - r:iy + r + 1, ix - r:ix + r + 1]
        t = w.sum()
        if t <= 0:
            return None
        dx, dy = 2 * (w * (xx - x)).sum() / t, 2 * (w * (yy - y)).sum() / t
        x, y = x + dx, y + dy
        if abs(dx) + abs(dy) < 2e-3:
            mxx, myy = (w * (xx - x) ** 2).sum() / t, (w * (yy - y) ** 2).sum() / t
            mxy = (w * (xx - x) * (yy - y)).sum() / t
            return x, y, np.hypot(mxx - myy, 2 * mxy) / (mxx + myy)
    return None


def _block(job):
    work, k, x0, y0, n = job
    s, pad, out = SIGMA[k], 96, []
    rgba = region(work, k, x0 - pad, y0 - pad, x0 + n + pad, y0 + n + pad)
    img = rgba[..., :3].astype(np.float32).sum(-1)
    solid = gaussian_filter((rgba[..., 3] > 0).astype(np.float32), 8 * s) > .98
    peaks = gaussian_filter(img, s) - gaussian_filter(img, 2.2 * s)
    noise = np.sqrt(gaussian_filter(peaks * peaks, 14 * s)) + 1.5
    found = (peaks == maximum_filter(peaks, int(5 * s) | 1)) & (peaks > 5) & (peaks > 2.5 * noise) & solid
    for iy, ix in zip(*np.nonzero(found[pad:pad + n, pad:pad + n])):
        iy, ix = iy + pad, ix + pad
        r = int(9 * s)
        near = img[iy - r:iy + r + 1, ix - r:ix + r + 1]
        # Saturated stars: widen the window to cover the flat core.
        core = np.sqrt((near >= .97 * near.max()).sum() / np.pi)
        w = max(1.3 * s, .8 * core + .6 * s) if near.max() >= 700 else 1.3 * s
        m = int(6 * w) + 3
        oy, ox = max(0, iy - m), max(0, ix - m)
        c = centroid(np.clip(img[oy:iy + m + 1, ox:ix + m + 1] - np.percentile(near, 25), 0, None), ix - ox, iy - oy, w)
        if c and np.hypot(c[0] + ox - ix, c[1] + oy - iy) <= max(2 * s, w):
            out.append((c[0] + ox + x0 - pad + .5, c[1] + oy + y0 - pad + .5, peaks[iy, ix], c[2]))
    return np.array(out).reshape(-1, 4)


def gaia(work):
    from astroquery.gaia import Gaia
    for name, ra, dec, radius, mag in (("m42", 83.855, -5.41, 2.6, 17.5), ("deep", 83.855, -5.41, 1.25, 20.5),
                                       ("wide", 84.7, .4, 21, 10.8)):
        path = Path(work) / f"gaia_{name}.fits"
        if not path.exists():
            Gaia.launch_job_async(
                "select ra,dec,ra_error,pmra,pmdec,parallax,phot_g_mean_mag from gaiadr3.gaia_source where "
                f"1=contains(point('ICRS',ra,dec),circle('ICRS',{ra},{dec},{radius})) and phot_g_mean_mag<{mag}",
            ).get_results().write(path)


def main():
    work = sys.argv[1]
    Path(work).mkdir(parents=True, exist_ok=True)
    gaia(work)
    for k, im in SETS.items():
        out = Path(work) / f"det_{k}.npy"
        if out.exists():
            continue
        tiles = wanted(work, k)
        download(work, k, im.level, tiles)
        blocks = sorted({(x // 4 * 1024, y // 4 * 1024) for x, y in tiles})
        with ProcessPoolExecutor() as pool:
            stars = np.vstack(list(pool.map(_block, [(work, k, x, y, 1024) for x, y in blocks], chunksize=2)))
        np.save(out, stars)
        print(f"{k}: {len(tiles)} tiles, {len(stars)} sources", flush=True)


if __name__ == "__main__":
    main()
