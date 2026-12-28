# Orion Nebula Explorer

The Orion Nebula in seven views from five telescopes, from backyard
astrophotography to NASA's Nancy Grace Roman Space Telescope and the James Webb
Space Telescope, all placed on the sky at once in WorldWide Telescope, each with
its own opacity slider in the Layers panel. Rings
mark 150 proplyds (young stars with planet-forming disks) and diamonds mark 42
JuMBOs (free-floating Jupiter-mass binary objects); select one for a card with
its details and, for 23 proplyds, a Hubble close-up. Built by Cupola Creative
Labs with the CosmicDS toolkit.

Live site: https://cupola.studio/orion-nebula/

This is the 2026 rebuild of the 2023 CosmicDS mini data story
(`minids/Orion-Nebula`, live at web.wwtassets.org/specials/2023/orion-nebula/),
on the same stack as the JWST Image Explorer. The first commit is the untouched
2023 source for reference.

## Stack

Vue 3 + Vue CLI 5, Yarn 4 (`node-modules` linker), Node 22,
`@wwtelescope/engine` 7.40.0 with `engine-pinia` 0.16, `@cosmicds/vue-toolkit` 0.2,
Vuetify 3 (only `<v-app>`), Font Awesome 6 SVG icons, Less. 2D only, so the only
engine patches are the tile-sharpness one in `src/tile-quality.ts` and the
registration one in `src/registration.ts`.

## Layer stack

The all-sky base is NASA's Deep Star Maps 2020 (`bgName` in `src/main.ts`);
the menu's sky-survey list still switches it. As in the 2023 app, every Place in `public/orion.wtml` is added once at boot as
an `ImageSetLayer` and stays on the sky; nothing is swapped or deleted.

- **Order:** `public/orion.wtml` lists the stack top first: the sharpest,
  smallest images first (MIRI, NIRCam, Hubble, Spitzer), then Roman, then the
  wide backyard view at the bottom. Each Place's `ZoomLevel` only sets how a
  fly-to frames it (Roman's, 4.2, keeps its rotated corners out of view up to about a 2:1 screen).
- **Images:** seven, slimmed from eleven in December 2026. Roman's 1.7° mosaic
  at about 0.1″ per pixel made VISTA, ESO/VST, HAWK-I and Don McCrady's image
  redundant; the full Hubble mosaic (heic0601a) replaced the Orion Bar crop
  (heic0601d) under the same name, and the NIRCam Orion Bar image (weic2315b)
  went because the NIRCam mosaics cover it.
- **Opening set:** `DEFAULT_SHOWN` in `orion-viewer.vue` (Harbison under the
  Roman start image) at 100%, the rest at 0%. The panel's Reset returns to this
  set.
- **Alternate renderings** (`src/variants.ts`): Roman also comes in an
  extra-contrast version (`cosmicds-data/orionnebulacontrast`, same tile grid
  and position). It is a Place in `orion.wtml` but not a layer of its own: a
  half-circle button on Roman's thumbnail (at the end of its slider row on
  phones, where thumbnails are hidden) crossfades the row between the two, and the row's
  slider drives whichever is showing. The variant draws just above its base;
  while both show, the base gets `(frac − a) / (1 − a)` so the pair never
  brightens mid-swap.
- **Hidden layers are disabled**, not just transparent: the engine's draw loop
  checks only `enabled`, so a 0% layer would still be drawn and fetch its tiles
  (about 150 extra tiles at startup with the opening set).
- **Layers panel** (`LayerPanel.vue`): top of the stack first; per image a
  name (fly to it), eye toggle (remembers the last opacity), slider and Solo;
  All / None / Reset.
- **Selecting** an image flies to it and, if it was hidden, fades it in over the
  end of the slew; nothing else changes. Tour stops (`TOUR_STOPS`) are scenes:
  each fades the stack to its own `show` list. The kiosk attract loop shows the
  opening set plus the image it flies to.
- This reverses audit item O2 (one image at a time with crossfades), and
  compare mode is gone: two sliders do the same job.
- Known look: each image's own dark sky (e.g. the NIRCam mosaics)
  covers the layers below it, so smaller images show as dark-edged rectangles,
  as in 2023. It is image content, not padding: every tile set already has
  transparent margins, so re-tiling would not change it.

## Commands

```bash
yarn install --immutable
yarn serve          # dev server on http://localhost:8080
yarn lint
yarn typecheck      # vue-tsc
yarn build          # production build into dist/ (no source maps)
yarn check:dist     # fails on .map/.tsbuildinfo in dist or dist over budget
yarn test           # Playwright smoke suite against dist/ (build first)
```

## URL parameters

| Parameter | Effect |
|---|---|
| `?image=<name>` | Open on that image (e.g. `?image=Hubble - Optical`). Kept in sync while browsing; Share copies it. |
| `?markers=proplyds`, `jumbos`, `none` | Which markers start visible (default both). Kept in sync. |
| `?contrast=roman-infrared` | Roman shows its extra-contrast rendering. Kept in sync; Share copies it. |
| `?layers=<slug>[:<pct>],…` or `none` | Which layers are visible and how much, top of the stack first (e.g. `?layers=jwst-miri,hubble-optical:40`). A bare slug is 100%; unlisted layers are 0. Slugs are the image names lower-cased and hyphenated. Omitted while the stack is the opening set; kept in sync; Share copies it. |
| `?kiosk=1` | Museum mode: no intro, external links become QR codes, idle → attract loop, nightly reload. Replaces the 2023 `Orion-Nebula-Kiosk` fork. |
| `?kioskIdle=<s>` | Kiosk testing override. |
| `?kioskStats=1` | Staff usage-stats panel (anonymous, local to the device). |
| `?tileq=<1..8>` | Override the tile-quality multiplier. |
| `?debug=1` | Install `window.orionApp` for the console. |

Set `VUE_APP_PUBLIC_URL` at build time for the kiosk take-home QR and the
social-preview tags (the deploy workflow sets it to https://cupola.studio/orion-nebula/).

## Data and authoring

- `public/orion.wtml`: started as `OrionNebula_v10.wtml` (2023) with every URL
  upgraded to https; `_authoring/` keeps the original and the earlier v3/v6
  versions. Roman's Place comes from the Roman first-images WTML (December
  2026) and the Hubble mosaic from
  `data1.wwtassets.org/cosmicds-data/heic0601a/index_rel.wtml`.
- **Registration to Gaia DR3** (December 2026): see [Registration](#registration).
- `src/data/proplyds.json`, `src/data/jumbos.json`, `public/cutouts/*.webp` are
  generated by `python tools/build_catalogs.py` from the 2023 tables in
  `_authoring/`. Rerun it after changing those tables.
- **Catalog positions.** The markers use the published positions
  (`jumbos_data.csv`, `proplyd_data.csv`). The 2023 app plotted copies nudged
  to match its NIRCam placement, which was itself about 0.85″ off:
  - JuMBOs (`datamod.py`): RA −0.00023988° (0.86″), Dec +0.0000693° (0.25″),
    giving `jumbos_data_2.csv` and `jumbo_data(42).ts`.
  - Proplyds: RA −0.000219° (0.79″), Dec +0.0000132° (0.05″), giving
    `proplyds_data_2.csv` (no script survives for this one).

  With the imagery on Gaia DR3, the published positions land within 0.16″ of
  their sources in Hubble and NIRCam (median over 48 and 66 proplyds); the
  nudged ones were 0.9″ off.
- **JuMBO columns.** The CSV header is a flattened two-row header. By value the
  columns after DEC are: primary mass (M☉), primary A_V, secondary mass, secondary
  A_V, projected separation (au), tertiary mass, tertiary A_V. JuMBO 24 reads as
  two ~11.5 M_Jup objects 28 au apart, matching Pearson & McCaughrean (2023).
- **Proplyd cutouts.** 30 HST cutouts from ESA/Hubble heic0917 (credit NASA/ESA
  and L. Ricci (ESO), CC BY 4.0). The build matches them to catalog names by
  designation (ignoring a dark-proplyd "d" prefix, an E/W component suffix, and an
  extra Dec digit); 23 match, near-misses are left unmatched.
- `_authoring/baseline-2023/` holds screenshots of the live 2023 site, and
  `tests/fixtures/` the current Places (regenerated from `orion.wtml`) and the 2023 catalog positions and intro text, used as
  acceptance references.

## Registration

Every image is registered star for star to Gaia DR3, in three parts:

1. **Placement**: `CenterX`, `CenterY`, `Rotation` and `BaseDegreesPerTile` in
   `public/orion.wtml` are the best shift, rotation and scale.
2. **Warp**: `src/data/registration.json` maps what a placement can't fix, on a
   grid of tile corners, and `src/registration.ts` moves each tile's corners by
   it. Hubble's mosaic is stitched from visits up to 0.1" apart; Roman's was
   projected about a point 0.8° from its centre; Harbison's 200 panels wander by up
   to 5' at the edges and jump by 2" to 5" where two of them join, which is why his
   grid is finer around M42. A tile that spans several grid points gets a finer mesh
   with a vertex on each, so that its edges bend exactly as those of the sharper
   tiles beside it do. Without that, the sky shows through as thin dark lines.
3. **Perspective fix** (also `src/registration.ts`): the engine's tile shader
   takes the depth of an image's centre to be 1 instead of cos θ, θ being how far
   the camera looks from that centre, so the picture slides by θ³/2. That is
   nothing at an image's centre and 0.3" at Roman's corners, but 110" for
   Harbison's mosaic at the nebula, 5.9° from its centre. (The mosaic itself is
   fine there: its 2023 placement was within 8".) Worth fixing upstream in
   `wwt-webgl-engine`; drop the patch if it is.

| Layer | Pixel | Star scatter before | After | Checked against |
|---|---|---|---|---|
| NIRCam short | 0.031" | 0.065" | 0.008" | Gaia, 194 stars |
| NIRCam long | 0.063" | 0.055" | 0.006" | Gaia, 425 |
| Hubble | 0.10" | 0.049" | 0.012" | Gaia, 1,020 |
| Roman | 0.11" | 0.050" | 0.006" | Gaia, 1,699 |
| Spitzer | 0.30" | 0.16" | 0.09" | Gaia, 851 |
| Harbison, near M42 | 1.64" | 10" | 0.25" | Gaia, 12,086 |

"Before" leaves out each layer's overall offset, which was a further 0.05" to
0.27" for the sharp images. In the running app, star separations between NIRCam,
Hubble and Roman went from about 0.16" to 0.04" or less.

What is left, and why:

- **Real motion.** The images span 2004 to 2026. The cluster's common drift is
  taken out, but each star also moves about 0.001" a year its own way (0.02"
  between Hubble and Roman), foreground and background stars more, and the
  Herbig-Haro jets and bow shocks much more. These should not line up.
- **Colours.** MIRI's blue and green are 0.07" apart in the published image, so
  only their mean can match.
- **Harbison's panel joins.** Across Roman's field 2.6% of his stars are still more
  than a pixel off (it was 13%), right where two panels meet: the image jumps
  there and the warp can only bend.
- **Harbison away from the nebula** is within 2" to 6" over most of the
  constellation (it was off by 30" to 200"), 8" to 16" towards its southern and
  western edges and worse in the last degree, where the panels bend sharply.

To redo it (after changing an image, say), in a Python with numpy, scipy, Pillow,
aiohttp, astropy and astroquery:

```bash
python tools/registration/measure.py WORKDIR   # tiles (2.5 GB), Gaia, star positions
python tools/registration/solve.py WORKDIR     # writes orion.wtml and registration.json
```

An imageset's `Url` picks its warp (`tiles` in `registration.json`), so new tiles
need a new solution. The warp and the perspective fix live in this app only:
other WWT apps loading `orion.wtml` get the placement alone.

## Tests

`tests/smoke.spec.ts` (on port 4175, or `PW_PORT`): boot with every layer in
catalog stack order, the opening set shown and the Cupola branding present;
slider, eye, Solo and All/None/Reset each setting engine opacity; every fixture
Place selectable and a hidden one shown on selection; the error card on a failed
catalog load; all 192 markers and their toggles/URL parameter; a JuMBO card with
its masses; deep links; tour stops as layer scenes; kiosk attract; the stats
panel; an axe scan; no overlapping panels at phone, landscape and tablet sizes;
three Gaia stars rendered within 0.06" of their positions in NIRCam, Hubble and
Roman, and four within a pixel (1.64") in Harbison's mosaic; and no gaps between coarse and
sharp tiles in Harbison's and Hubble's mosaics with 40% of the tiles held back.
