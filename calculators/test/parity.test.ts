import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { baseRates, priceQuote, priceRange, type Quote, type Setup, type TradeSpec } from "../src/engine";
import * as specs from "../src/generated";

interface Case {
  trade: string;
  id: string;
  setup: Setup;
  quote: Quote;
  expected: null | Record<string, number> & { range: [number, number] };
}

const cases: Case[] = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../tests/fixtures/calculator_cases.json", import.meta.url)), "utf8"),
);
const byTrade: Record<string, TradeSpec> = Object.fromEntries(Object.values(specs).map((s) => [s.trade, s]));
const REL = 1e-12;

function close(got: number, want: number, what: string) {
  const tol = REL * Math.max(1, Math.abs(want));
  expect(Math.abs(got - want), what).toBeLessThanOrEqual(tol);
}

describe("JS engine matches the Python reference model", () => {
  it("has fixtures for every trade", () => {
    expect(new Set(cases.map((c) => c.trade)).size).toBe(Object.keys(byTrade).length);
    expect(cases.length).toBeGreaterThanOrEqual(300);
  });

  it.each(cases.map((c) => [c.id, c] as const))("%s", (_id, c) => {
    const spec = byTrade[c.trade];
    const rates = baseRates(spec);
    const r = priceQuote(spec, c.setup, c.quote, rates);
    if (c.expected === null) {
      expect(r).toBeNull();
      return;
    }
    expect(r).not.toBeNull();
    expect(r!.price).toBe(c.expected.price);
    for (const k of ["personHours", "onsiteHours", "paidHours", "cost", "walkAway", "profitPerHour"] as const) {
      close(r![k], c.expected[k], k);
    }
    expect(priceRange(spec, c.setup, c.quote, rates)).toEqual(c.expected.range);
  });
});
