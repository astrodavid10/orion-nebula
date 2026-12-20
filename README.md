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
Vuetify 3 (only `<v-app>`), Font Awesome 6 SVG icons, Less. 2D only, so no engine
patches beyond the tile-sharpness one in `src/tile-quality.ts`.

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
- **Registration to Gaia DR3** (December 2026). Each layer was rendered alone in
  small fields, its star centroids matched to Gaia DR3 positions, and its
  `CenterX`/`CenterY` shifted by the median offset. A pure shift was enough: no
  layer but Harbison's showed a rotation or scale error.

  | Layer | Off by, before | After (worst field) |
  |---|---|---|
  | Roman | 3.4″ (1.6″ W, 3.0″ N), uniform over the mosaic | 0.25″ inner, 0.37″ at the edges |
  | NIRCam short and long | 0.85″ (0.8″ W, 0.3″ N) | 0.10″ |
  | Spitzer | 1.5″ W | 0.5″ (its pixels are 1.2″) |
  | MIRI | 0.7″ W | 0.01″ (4 stars) |
  | Hubble | 0.15″ | unchanged |

  Matt Harbison's 29° mosaic was about 110″ off at the nebula (14″ E, 108″ N),
  so fading from Roman to Harbison jumped the picture up and to the left. Its
  error is not a shift: compared with Gaia over 25 fields across the
  constellation and with Roman over 21 fields around M42, the mosaic is
  squeezed north–south by about 1.7% near the nebula but only about 0.2%
  east–west, so it was not made in the TAN projection WWT assumes about its
  centre. A TAN imageset can only shift, rotate and scale uniformly, so its
  `CenterX`/`CenterY`/`Rotation`/`BaseDegreesPerTile` were refitted to both sets
  of fields at once (`OffsetX`/`OffsetY` would model the stretch, but large
  values made the engine draw the image blurred and misplaced). Now Harbison is
  3″ from Roman at the nebula's centre, 8″ median (17″ worst) across the opening
  view and up to 34″ at Roman's corners; over the wider constellation the
  median error drops from 58″ to 48″ and the worst from 115″ to 66″. A full fix
  needs the mosaic re-tiled from its source with toasty.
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

## Tests

`tests/smoke.spec.ts` (on port 4175, or `PW_PORT`): boot with every layer in
catalog stack order, the opening set shown and the Cupola branding present;
slider, eye, Solo and All/None/Reset each setting engine opacity; every fixture
Place selectable and a hidden one shown on selection; the error card on a failed
catalog load; all 192 markers and their toggles/URL parameter; a JuMBO card with
its masses; deep links; tour stops as layer scenes; kiosk attract; the stats
panel; an axe scan; and no overlapping panels at phone, landscape and tablet sizes.
