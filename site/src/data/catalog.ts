import { houseCleaning, pressureWashing, windowCleaning } from "@calc/generated";
import type { TradeSpec } from "@calc/engine";

export interface TradeMeta {
  slug: string;
  spec: TradeSpec;
  name: string;           // short trade name
  calcTitle: string;
  calcIntro: string;
  unitHelp: string;
  faq: [string, string][];
}

export const TRADES: TradeMeta[] = [
  {
    slug: "pressure-washing",
    spec: pressureWashing,
    name: "Pressure Washing",
    calcTitle: "Pressure Washing Price Calculator",
    calcIntro: "Price a driveway or house wash from square footage, condition and crew size, and see what the job pays per hour before you quote.",
    unitHelp: "Square feet of the surface you will clean.",
    faq: [
      ["How do I price pressure washing per square foot?",
        "Start from how many square feet your crew cleans per hour on that surface, add setup and travel time, then cover labor, chemicals, vehicle and overhead before adding your margin. The calculator does exactly that and shows each piece."],
      ["Why does the calculator show a range?",
        "Production speed varies from crew to crew. The range shows the price if you work 15% faster or slower than the base rate. The Pro workbook narrows it to your own measured speed."],
      ["Does this include sales tax?",
        "No. Prices are before tax. Check your state's rules for service taxes."],
    ],
  },
  {
    slug: "house-cleaning",
    spec: houseCleaning,
    name: "House Cleaning",
    calcTitle: "House Cleaning Price Calculator",
    calcIntro: "Quote standard, deep and move-out cleans from square footage and home condition, and see your profit per hour on every job.",
    unitHelp: "Finished square feet of the home.",
    faq: [
      ["How much should I charge for a house cleaning?",
        "Charge enough to cover the hours the clean really takes, your supplies, travel and overhead, plus your margin. A flat hourly rate hides jobs that run long; pricing from square footage and condition keeps each quote tied to the work."],
      ["How is a deep clean priced differently?",
        "A deep clean covers fewer square feet per hour than a standard clean, so the same home takes longer and costs more. Pick the service type and the calculator uses the matching rate."],
      ["What should my job minimum be?",
        "High enough that a small job still pays for the drive and setup. Set it in the advanced costs; any quote below it is raised to the minimum."],
    ],
  },
  {
    slug: "window-cleaning",
    spec: windowCleaning,
    name: "Window Cleaning",
    calcTitle: "Window Cleaning Price Calculator",
    calcIntro: "Price window jobs per pane by window type, sides and story, and check the job pays before you climb the ladder.",
    unitHelp: "Number of panes of this window type.",
    faq: [
      ["How do window cleaners price per pane?",
        "Each window type takes a different time per pane: French panes are slow, picture windows are fast. Price from panes per hour for the type, then adjust for inside and outside, story and hard water."],
      ["Should second-story windows cost more?",
        "Yes. Ladder work is slower and riskier. The story setting increases the time per pane, which flows into the price."],
      ["What about screens and tracks?",
        "Those are add-ons in the workbook. The free calculator covers the main window types."],
    ],
  },
];

export interface Product {
  sku: string;
  trade: TradeMeta;
  edition: "core" | "pro";
  price: number;
  title: string;
}

export const PRICES = { core: 29, pro: 49, "bundle-core": 69, "bundle-pro": 119 } as const;

export const PRODUCTS: Product[] = TRADES.flatMap((t) =>
  (["core", "pro"] as const).map((edition) => ({
    sku: `${t.slug}-${edition}`,
    trade: t,
    edition,
    price: PRICES[edition],
    title: `${t.name} ${edition === "core" ? "Core" : "Pro"} Workbook`,
  })),
);

export const CORE_FEATURES = [
  "Pricing model built for the trade, not a generic sheet",
  "Quote at the curb: six fields, one price, works on a phone",
  "Detailed quote with up to 10 lines and add-ons",
  "Printable client quote sheet",
  "Job minimum and profit per hour on every quote",
  "Basic job log: estimated vs actual time",
];

export const PRO_FEATURES = [
  "Everything in Core",
  "Calibrated Quoting: learns your real production speed from your job log",
  "Enter past jobs on day one to start calibrated",
  "Walk-away price: the lowest price that still pays you",
  "Profit by client after three jobs, including drive time and callbacks",
  "Dashboard: profit per hour by job type",
];

// Numbers on the How We Test page. Update when the suites change.
export const QUALITY = {
  asOf: "2026-12-16",
  engineTests: 19,
  workbookCases: 630,
  calculatorCases: 300,
  sheetsTrades: 3,
};
