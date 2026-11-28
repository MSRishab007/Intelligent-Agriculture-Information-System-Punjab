// Colour follows the entity: a crop has one colour in every chart, tile and chip.
// Class names are written out in full so Tailwind can see them.
import type { MapMeasure } from "./api";

export interface Tone { bar: string; stroke: string; area: string; dot: string; chip: string; text: string }

const TONES: Record<string, Tone> = {
  wheat: { bar: "bg-crop-wheat", stroke: "stroke-crop-wheat", area: "fill-crop-wheat-soft", dot: "fill-crop-wheat", chip: "bg-crop-wheat-soft text-crop-wheat", text: "text-crop-wheat" },
  rice: { bar: "bg-crop-rice", stroke: "stroke-crop-rice", area: "fill-crop-rice-soft", dot: "fill-crop-rice", chip: "bg-crop-rice-soft text-crop-rice", text: "text-crop-rice" },
  cotton: { bar: "bg-crop-cotton", stroke: "stroke-crop-cotton", area: "fill-crop-cotton-soft", dot: "fill-crop-cotton", chip: "bg-crop-cotton-soft text-crop-cotton", text: "text-crop-cotton" },
  mustard: { bar: "bg-crop-mustard", stroke: "stroke-crop-mustard", area: "fill-crop-mustard-soft", dot: "fill-crop-mustard", chip: "bg-crop-mustard-soft text-crop-mustard", text: "text-crop-mustard" },
  barley: { bar: "bg-crop-barley", stroke: "stroke-crop-barley", area: "fill-crop-barley-soft", dot: "fill-crop-barley", chip: "bg-crop-barley-soft text-crop-barley", text: "text-crop-barley" },
  maize: { bar: "bg-crop-maize", stroke: "stroke-crop-maize", area: "fill-crop-maize-soft", dot: "fill-crop-maize", chip: "bg-crop-maize-soft text-crop-maize", text: "text-crop-maize" },
  other: { bar: "bg-crop-other", stroke: "stroke-crop-other", area: "fill-crop-other-soft", dot: "fill-crop-other", chip: "bg-crop-other-soft text-crop-other", text: "text-crop-other" },
};
export const WATER: Tone = { bar: "bg-accent", stroke: "stroke-accent", area: "fill-accent-soft", dot: "fill-accent", chip: "bg-accent-soft text-accent-strong", text: "text-accent" };
export const LAND_CHIP = "bg-land-soft text-land";
export const WEATHER_CHIP = "bg-weather-soft text-weather";
export const SOIL_CHIP = "bg-soil-soft text-soil";

const CROP_KEY: Record<string, string> = {
  "Wheat": "wheat", "Rice (Paddy)": "rice", "Cotton": "cotton", "Rapeseed & Mustard": "mustard", "Barley": "barley", "Maize": "maize",
};
export const cropTone = (crop: string): Tone => TONES[CROP_KEY[crop] ?? "other"];

/** Tile map: one hue per measure. Each entry is five steps of [background + text] classes, low to high. */
export const RAMPS: Record<MapMeasure, { steps: string[]; swatch: string[] }> = {
  wheat_yield: {
    steps: ["bg-ramp-gold-1 text-ink", "bg-ramp-gold-2 text-ink", "bg-ramp-gold-3 text-ink", "bg-ramp-gold-4 text-ink", "bg-ramp-gold-5 text-accent-ink"],
    swatch: ["bg-ramp-gold-1", "bg-ramp-gold-2", "bg-ramp-gold-3", "bg-ramp-gold-4", "bg-ramp-gold-5"],
  },
  rice_yield: {
    steps: ["bg-ramp-teal-1 text-ink", "bg-ramp-teal-2 text-ink", "bg-ramp-teal-3 text-ink", "bg-ramp-teal-4 text-ink", "bg-ramp-teal-5 text-accent-ink"],
    swatch: ["bg-ramp-teal-1", "bg-ramp-teal-2", "bg-ramp-teal-3", "bg-ramp-teal-4", "bg-ramp-teal-5"],
  },
  cropped_area: {
    steps: ["bg-ramp-olive-1 text-ink", "bg-ramp-olive-2 text-ink", "bg-ramp-olive-3 text-ink", "bg-ramp-olive-4 text-ink", "bg-ramp-olive-5 text-accent-ink"],
    swatch: ["bg-ramp-olive-1", "bg-ramp-olive-2", "bg-ramp-olive-3", "bg-ramp-olive-4", "bg-ramp-olive-5"],
  },
  groundwater: {
    steps: ["bg-ramp-blue-1 text-ink", "bg-ramp-blue-2 text-ink", "bg-ramp-blue-3 text-ink", "bg-ramp-blue-4 text-accent-ink", "bg-ramp-blue-5 text-accent-ink"],
    swatch: ["bg-ramp-blue-1", "bg-ramp-blue-2", "bg-ramp-blue-3", "bg-ramp-blue-4", "bg-ramp-blue-5"],
  },
  wells_falling: {
    steps: ["bg-ramp-rust-1 text-ink", "bg-ramp-rust-2 text-ink", "bg-ramp-rust-3 text-ink", "bg-ramp-rust-4 text-accent-ink", "bg-ramp-rust-5 text-accent-ink"],
    swatch: ["bg-ramp-rust-1", "bg-ramp-rust-2", "bg-ramp-rust-3", "bg-ramp-rust-4", "bg-ramp-rust-5"],
  },
  soil_oc: {
    steps: ["bg-ramp-brown-1 text-ink", "bg-ramp-brown-2 text-ink", "bg-ramp-brown-3 text-ink", "bg-ramp-brown-4 text-accent-ink", "bg-ramp-brown-5 text-accent-ink"],
    swatch: ["bg-ramp-brown-1", "bg-ramp-brown-2", "bg-ramp-brown-3", "bg-ramp-brown-4", "bg-ramp-brown-5"],
  },
};
