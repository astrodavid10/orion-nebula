// Alternate renderings of a layer: the same pixels, processed differently.
// The panel shows one row per layer; a variant swaps that row's image in place
// (a toggle on its thumbnail) instead of being a separate layer. Each variant is
// a Place in orion.wtml, so the engine knows its imageset; it is drawn just
// above its base layer and shares the base layer's slider.

export interface LayerVariant {
  // Place name of the layer it belongs to.
  base: string;
  // Place name of the alternate imageset in orion.wtml.
  place: string;
  // Button wording, e.g. "Extra contrast".
  label: string;
}

export const VARIANTS: LayerVariant[] = [
  {
    base: "Roman - Infrared",
    place: "Roman - Infrared (extra contrast)",
    label: "Extra contrast",
  },
];

const norm = (s: string) => s.trim().toLowerCase();

export function variantForBase(name: string): LayerVariant | null {
  return VARIANTS.find((v) => norm(v.base) === norm(name)) ?? null;
}

export function isVariantPlace(name: string): boolean {
  return VARIANTS.some((v) => norm(v.place) === norm(name));
}
