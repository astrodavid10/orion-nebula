// Star-for-star registration of the imagery (README: "Registration").
//
// A WTML imageset can only be shifted, rotated and scaled. That leaves errors
// you can see up close: the Hubble mosaic is stitched from visits that disagree
// by up to 0.1", Roman's was projected about a point 0.8 degrees from the one
// WWT assumes, and Matt Harbison's 200 panels wander by up to 5'. Two patches
// to the engine take care of the rest; importing this module installs them once,
// before any tile is built.
//
// 1. Warp. data/registration.json holds, per imageset, a grid of small
//    corrections measured from stars (tools/registration/). Every tile corner is
//    moved by the correction at that spot, so the image bends to fit the sky.
//    The engine draws a tile as four flat squares; one that spans several nodes
//    gets a finer mesh with a vertex on each. Otherwise its edges stay straight
//    where a sharper tile next to it bends, and the sky shows through the gap.
//
// 2. Perspective. The engine draws a study's tiles relative to the study's
//    centre, but its shader takes the centre's depth to be 1 when it is
//    cos(theta), theta being how far the camera looks from that centre. The
//    picture slides by theta^3/2: nothing at the centre, 0.3" at Roman's corners
//    and 110" for Harbison's mosaic at the Orion Nebula, 6 degrees from its
//    centre. Dividing the projection by the true depth makes it exact.
import * as wwt from "@wwtelescope/engine";
import registrationData from "./data/registration.json";

interface WarpGrid {
  // Cells across the whole tile pyramid (one cell = BaseDegreesPerTile / cells).
  cells: number;
  // First node's column and row, and how many nodes there are each way.
  x0: number;
  y0: number;
  nx: number;
  ny: number;
  // Milliarcseconds per count.
  unit: number;
  // Corrections at the nodes, row by row: right and up in the image.
  dx: number[];
  dy: number[];
}

interface Registration {
  // Tile folders this applies to (matched inside the imageset's Url).
  tiles: string[];
  // Finest first; the first grid that covers a point is used.
  grids: WarpGrid[];
}

const REGISTRATION = registrationData as Registration[];
const DEG_PER_MAS = 1 / 3.6e6;
// Most mesh cells along a tile's side. Only the two or three widest levels would
// want more, and a cell is then 4 texels across: too small for a gap to show.
const MAX_DIVISIONS = 64;

// The parts of the engine used here that its type declarations leave out.
/* eslint-disable @typescript-eslint/no-explicit-any */
const engine = wwt as any;

function covers(g: WarpGrid, i: number, j: number): boolean {
  return i >= g.x0 && j >= g.y0 && i <= g.x0 + g.nx - 1 && j <= g.y0 + g.ny - 1;
}

const clamp = (v: number, max: number) => Math.min(max, Math.max(0, v));

/** Bilinear correction, in degrees right and up, at tangent-plane (lng, lat). */
export function warpAt(
  reg: Registration, baseDegrees: number, right: number, down: number,
): [number, number] {
  const grids = reg.grids;
  const g = grids.find((q) => covers(q, right / baseDegrees * q.cells, down / baseDegrees * q.cells))
    ?? grids[grids.length - 1];
  // Beyond the last grid, hold its edge value.
  const x = clamp(right / baseDegrees * g.cells - g.x0, g.nx - 1);
  const y = clamp(down / baseDegrees * g.cells - g.y0, g.ny - 1);
  const i = Math.min(Math.floor(x), g.nx - 2);
  const j = Math.min(Math.floor(y), g.ny - 2);
  const u = x - i;
  const v = y - j;
  const k = j * g.nx + i;
  const mix = (a: number[]) =>
    (a[k] * (1 - u) + a[k + 1] * u) * (1 - v) + (a[k + g.nx] * (1 - u) + a[k + g.nx + 1] * u) * v;
  const s = g.unit * DEG_PER_MAS;
  return [mix(g.dx) * s, mix(g.dy) * s];
}

const w = window as any;
if (!w.__registrationInstalled) {
  const byDataset = new WeakMap<object, Registration | null>();
  const registrationFor = (dataset: any): Registration | null => {
    let reg = byDataset.get(dataset);
    if (reg === undefined) {
      const url: string = dataset.get_url() ?? "";
      reg = REGISTRATION.find((r) => r.tiles.some((t) => url.includes(t))) ?? null;
      byDataset.set(dataset, reg);
    }
    return reg;
  };

  const tileProto = engine.TangentTile.prototype;
  const origGeoTo3dTan = tileProto.geoTo3dTan;
  tileProto.geoTo3dTan = function (this: any, lat: number, lng: number): unknown {
    const ds = this.dataset;
    const reg = registrationFor(ds);
    if (!reg) { return origGeoTo3dTan.call(this, lat, lng); }
    const base: number = ds.get_baseTileDegrees();
    const right = lng + base / ds.get_widthFactor() - ds.get_offsetX();
    const down = base / 2 + ds.get_offsetY() - lat;
    const [dRight, dUp] = warpAt(reg, base, right, down);
    return origGeoTo3dTan.call(this, lat + dUp, lng + dRight);
  };

  const origCreateGeometry = tileProto.createGeometry;
  tileProto.createGeometry = function (this: any, renderContext: any): boolean {
    if (this.geometryCreated) { return true; }
    const done: boolean = origCreateGeometry.call(this, renderContext);
    const reg = registrationFor(this.dataset);
    const gl = renderContext.gl;
    if (!reg || !gl) { return done; }
    const nodes = Math.max(...reg.grids.map((g) => g.cells)) / 2 ** this.level;
    const n = Math.min(MAX_DIVISIONS, nodes);
    // One node spacing or less: the engine's own corners say it all.
    if (n < 2) { return done; }

    // Same layout as the engine's: x, y, z, u, v from the top left, and one
    // index buffer per quarter, since a quarter is dropped once its child loads.
    const { latMin: top, lngMin: left } = this.getLatLngEdges();
    const step = this.dataset.get_baseTileDegrees() / 2 ** this.level / n;
    const vertices = new Float32Array((n + 1) * (n + 1) * 5);
    let at = 0;
    for (let j = 0; j <= n; j++) {
      for (let i = 0; i <= n; i++) {
        const p = this.geoTo3dTan(top - j * step, left + i * step).subtract(this.globalCenter);
        vertices.set([p.x, p.y, p.z, i / n, j / n], at);
        at += 5;
      }
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, this._vertexBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);

    const half = n / 2;
    this.triangleCount = half * half * 2;
    for (let quarter = 0; quarter < 4; quarter++) {
      const i0 = quarter % 2 * half;
      const j0 = Math.floor(quarter / 2) * half;
      const indices = new Uint16Array(this.triangleCount * 3);
      at = 0;
      for (let j = j0; j < j0 + half; j++) {
        for (let i = i0; i < i0 + half; i++) {
          const a = j * (n + 1) + i;
          const b = a + n + 1;
          indices.set([a, b, a + 1, b, b + 1, a + 1], at);
          at += 6;
        }
      }
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this._indexBuffers[quarter]);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    }
    return done;
  };

  const origUse = engine.TileShader.use;
  engine.TileShader.use = function (renderContext: any, ...args: any[]): void {
    origUse.call(engine.TileShader, renderContext, ...args);
    const c = args[args.length - 1]; // centerWorld
    const gl = renderContext.gl;
    // Same test as the engine's: tiles without a centre are drawn directly.
    if (!gl || !c || c.lengthSq() <= 0.001) { return; }
    const proj = renderContext.get_projection();
    const m = engine.Matrix3d.multiplyMatrix(
      engine.Matrix3d.multiplyMatrix(renderContext.get_world(), renderContext.get_view()), proj);
    const depth = c.x * m.get_m14() + c.y * m.get_m24() + c.z * m.get_m34() + m.get_m44();
    if (!(depth > 0.01)) { return; }
    const scaled = proj.floatArray().map((v: number) => v / depth);
    gl.uniformMatrix4fv(engine.TileShader.projMatLoc, false, scaled);
  };
  w.__registrationInstalled = true;
}
/* eslint-enable @typescript-eslint/no-explicit-any */
