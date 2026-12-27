"""Where the WWT engine puts each pixel of a TAN tile pyramid, and back.

A copy of the engine's TangentTile.geoTo3dTan and ImageSet matrix. "Native
pixels" are counted across the whole pyramid at its deepest level, with pixel
centres at +0.5.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WTML = ROOT / "public" / "orion.wtml"
RAD = np.pi / 180
# Tangent point of the working plane: east and north in arcsec from here.
RA0, DEC0 = 83.82, -5.40

# Short keys for the layers, by Place name.
LAYERS = {
    "miri": "JWST - MIRI",
    "lw": "JWST - NIRCam Long-wavelength",
    "sw": "JWST - NIRCam Short-wavelength",
    "hst": "Hubble - Optical",
    "sp": "Spitzer - Visible and Infrared Composite",
    "ro": "Roman - Infrared",
    "har": "Matt Harbison - HA-LRGB",
}


def _rx(v):
    c, s = np.cos(v), np.sin(v)
    return np.array([[1, 0, 0], [0, c, s], [0, -s, c]])


def _ry(v):
    c, s = np.cos(v), np.sin(v)
    return np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])


def _rz(v):
    c, s = np.cos(v), np.sin(v)
    return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])


class Imageset:
    def __init__(self, base, cx, cy, rot, ox, oy, level, width_factor, url):
        self.base, self.cx, self.cy, self.rot = base, cx, cy, rot
        self.ox, self.oy, self.level, self.wf, self.url = ox, oy, level, width_factor, url

    def moved(self, **kw):
        """A copy with some placement values changed (cx, cy, rot, base)."""
        args = dict(base=self.base, cx=self.cx, cy=self.cy, rot=self.rot, ox=self.ox, oy=self.oy,
                    level=self.level, width_factor=self.wf, url=self.url)
        args.update(kw)
        return Imageset(**args)

    @property
    def matrix(self):
        return _rx(self.rot * RAD) @ _rz(self.cy * RAD) @ _ry((360 - self.cx) * RAD)

    @property
    def deg_per_px(self):
        return self.base / (256 * 2 ** self.level)

    @property
    def stretch(self):
        # The engine scales the plane so that half a base tile is tan(base/2).
        return np.tan(self.base / 2 * RAD) / (self.base / 2)

    @property
    def scale(self):
        """Arcsec per native pixel at the centre."""
        return self.deg_per_px * self.stretch / RAD * 3600

    def to_sky(self, x, y):
        lng = np.asarray(x, float) * self.deg_per_px - self.base / self.wf + self.ox
        lat = self.base / 2 - np.asarray(y, float) * self.deg_per_px + self.oy
        p = np.stack([np.ones_like(lng), lat * self.stretch, -lng * self.stretch], -1) @ self.matrix
        r = np.sqrt((p ** 2).sum(-1))
        return np.degrees(np.arctan2(p[..., 2], p[..., 0])) % 360, np.degrees(np.arcsin(p[..., 1] / r))

    def to_px(self, ra, dec):
        ra, dec = np.asarray(ra, float) * RAD, np.asarray(dec, float) * RAD
        v = np.stack([np.cos(ra) * np.cos(dec), np.sin(dec), np.sin(ra) * np.cos(dec)], -1) @ self.matrix.T
        lat, lng = v[..., 1] / v[..., 0] / self.stretch, -v[..., 2] / v[..., 0] / self.stretch
        return ((lng + self.base / self.wf - self.ox) / self.deg_per_px,
                (self.base / 2 + self.oy - lat) / self.deg_per_px)

    def to_plane(self, x, y):
        return to_plane(*self.to_sky(x, y))

    def from_plane(self, e, n):
        return self.to_px(*from_plane(e, n))


def to_plane(ra, dec):
    a, d, d0 = (np.asarray(ra) - RA0) * RAD, np.asarray(dec) * RAD, DEC0 * RAD
    q = (np.sin(d0) * np.sin(d) + np.cos(d0) * np.cos(d) * np.cos(a)) * RAD / 3600
    return np.cos(d) * np.sin(a) / q, (np.cos(d0) * np.sin(d) - np.sin(d0) * np.cos(d) * np.cos(a)) / q


def from_plane(e, n):
    x, y, d0 = np.asarray(e) / 3600 * RAD, np.asarray(n) / 3600 * RAD, DEC0 * RAD
    q = np.cos(d0) - y * np.sin(d0)
    return (RA0 + np.degrees(np.arctan2(x, q)),
            np.degrees(np.arctan2(np.sin(d0) + y * np.cos(d0), np.hypot(x, q))))


def load(path=WTML):
    out = {}
    for place in ET.parse(path).getroot().iter("Place"):
        i = place.find(".//ImageSet")
        f = lambda k: float(i.get(k, 0))  # noqa: E731
        out[place.get("Name")] = Imageset(
            f("BaseDegreesPerTile"), f("CenterX"), f("CenterY"), f("Rotation"), f("OffsetX"), f("OffsetY"),
            int(i.get("TileLevels")), int(i.get("WidthFactor")), i.get("Url"))
    return {k: out[name] for k, name in LAYERS.items()}
