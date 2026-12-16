// Core pricing engine for the free calculators.
// Mirrors engine/pricing.py operation by operation; tests/calculators checks parity on shared fixtures.

export interface JobType {
  id: string;
  label: string;
  unit: string;
  rate: number; // base rate r0, units per person-hour
  materialCostPerUnit: number;
  setupMinutes: number;
}

export interface Option {
  id: string;
  label: string;
  factor: number;
}

export interface Modifier {
  id: string;
  label: string;
  appliesTo: string[];
  options: Option[];
}

export interface Addon {
  id: string;
  label: string;
  minutes: number;
  cost: number;
}

export interface TradeSpec {
  trade: string;
  label: string;
  version: string;
  mode: "test" | "release";
  jobTypes: JobType[];
  modifiers: Modifier[];
  addons: Addon[];
  calculator: { jobTypes: string[]; modifiers: string[] };
  pricing: { roundTo: number; rangePct: number };
}

export interface Setup {
  wage: number;
  burden: number;
  vehiclePerMile: number;
  overheadMonthly: number;
  billableHoursMonthly: number;
  targetMargin: number;
  jobMinimum: number;
  minProfitPerHour: number;
}

export interface Line {
  jobType: string;
  units: number;
  modifiers?: Record<string, string>;
}

export interface Quote {
  lines: Line[];
  crewSize: number;
  travelMinutes?: number;
  travelMiles?: number;
  addons?: string[];
}

export interface Result {
  personHours: number;
  onsiteHours: number;
  paidHours: number;
  cost: number;
  price: number;
  walkAway: number;
  profitPerHour: number;
}

function job(spec: TradeSpec, id: string): JobType {
  const j = spec.jobTypes.find((x) => x.id === id);
  if (!j) throw new Error(`${spec.trade}: unknown job type ${id}`);
  return j;
}

function addon(spec: TradeSpec, id: string): Addon {
  const a = spec.addons.find((x) => x.id === id);
  if (!a) throw new Error(`${spec.trade}: unknown addon ${id}`);
  return a;
}

export function lineFactor(spec: TradeSpec, line: Line): number {
  let f = 1.0;
  const sel = line.modifiers ?? {};
  for (const mod of spec.modifiers) {
    if (mod.appliesTo.includes(line.jobType) && mod.id in sel) {
      const opt = mod.options.find((o) => o.id === sel[mod.id]);
      if (!opt) throw new Error(`modifier ${mod.id}: unknown option ${sel[mod.id]}`);
      f *= opt.factor;
    }
  }
  return f;
}

export function roundUp(x: number, step: number): number {
  // matches Python: math.ceil(round(x / step, 9)) * step
  const q = Math.round((x / step) * 1e9) / 1e9;
  return Math.ceil(q) * step;
}

export function baseRates(spec: TradeSpec): Record<string, number> {
  return Object.fromEntries(spec.jobTypes.map((j) => [j.id, j.rate]));
}

export function priceQuote(
  spec: TradeSpec,
  setup: Setup,
  quote: Quote,
  rates: Record<string, number>,
  roundTo: number = spec.pricing.roundTo,
): Result | null {
  const active = quote.lines.filter((l) => l.units > 0);
  const addons = (quote.addons ?? []).map((a) => addon(spec, a));
  if (active.length === 0 && addons.length === 0) return null;
  if (quote.crewSize < 1) throw new Error("crewSize must be >= 1");

  const n = quote.crewSize;
  let H = 0;
  for (const l of active) H += (l.units * lineFactor(spec, l)) / rates[l.jobType];
  let addonMin = 0;
  for (const a of addons) addonMin += a.minutes;
  H += addonMin / 60.0;

  let setupMin = 0;
  for (const l of active) setupMin = Math.max(setupMin, job(spec, l.jobType).setupMinutes);
  const D = H / n + setupMin / 60.0;
  const travelH = (quote.travelMinutes ?? 0) / 60.0;
  const timeH = D + travelH;
  const L = n * timeH;

  let materials = 0;
  for (const l of active) materials += l.units * job(spec, l.jobType).materialCostPerUnit;
  let addonCost = 0;
  for (const a of addons) addonCost += a.cost;
  materials += addonCost;

  const overheadPerHour = setup.billableHoursMonthly <= 0 ? 0 : setup.overheadMonthly / setup.billableHoursMonthly;
  const C =
    L * setup.wage * (1 + setup.burden) +
    materials +
    (quote.travelMiles ?? 0) * setup.vehiclePerMile +
    timeH * overheadPerHour;

  const P = roundUp(Math.max(setup.jobMinimum, C / (1 - setup.targetMargin)), roundTo);
  const W = C + setup.minProfitPerHour * timeH;
  const pih = timeH > 0 ? (P - C) / timeH : 0;
  return { personHours: H, onsiteHours: D, paidHours: L, cost: C, price: P, walkAway: W, profitPerHour: pih };
}

export function priceRange(
  spec: TradeSpec,
  setup: Setup,
  quote: Quote,
  rates: Record<string, number>,
  rangePct: number = spec.pricing.rangePct,
  roundTo: number = spec.pricing.roundTo,
): [number, number] | null {
  const fast: Record<string, number> = {};
  const slow: Record<string, number> = {};
  for (const [k, v] of Object.entries(rates)) {
    fast[k] = v * (1 + rangePct);
    slow[k] = v * (1 - rangePct);
  }
  const lo = priceQuote(spec, setup, quote, fast, roundTo);
  const hi = priceQuote(spec, setup, quote, slow, roundTo);
  if (!lo || !hi) return null;
  return [lo.price, hi.price];
}
