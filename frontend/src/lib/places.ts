export type Place = { name: string; authority: string; lat: number; lng: number };

export const SCHEMES: Place[] = [
  { name: "Johar Town", authority: "LDA", lat: 31.4697, lng: 74.2728 },
  { name: "DHA Phase 6", authority: "LDA", lat: 31.472, lng: 74.457 },
  { name: "Bahria Town Lahore", authority: "LDA", lat: 31.37, lng: 74.185 },
  { name: "Gulberg III", authority: "LDA", lat: 31.512, lng: 74.345 },
  { name: "Model Town", authority: "LDA", lat: 31.483, lng: 74.326 },
  { name: "Wapda Town", authority: "LDA", lat: 31.43, lng: 74.265 },
  { name: "F-11, Islamabad", authority: "CDA", lat: 33.683, lng: 72.988 },
  { name: "Madina Town, Faisalabad", authority: "FDA", lat: 31.43, lng: 73.11 },
  { name: "Satellite Town, Rawalpindi", authority: "RDA", lat: 33.638, lng: 73.07 },
  { name: "Gulgasht, Multan", authority: "MDA", lat: 30.22, lng: 71.48 },
];

/** City centre of each authority, used to open the map near the right place. */
export const AUTHORITY_CENTER: Record<string, [number, number]> = {
  LDA: [31.5204, 74.3587],
  CDA: [33.6844, 73.0479],
  FDA: [31.4504, 73.135],
  RDA: [33.5651, 73.0169],
  MDA: [30.1575, 71.5249],
  DHA: [31.4697, 74.4071],
};
