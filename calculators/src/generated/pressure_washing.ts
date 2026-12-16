// GENERATED from specs/trades/pressure_washing.yaml by calculators/codegen.py. Do not edit.
import type { TradeSpec } from "../engine";

export const pressureWashing: TradeSpec = {
  "trade": "pressure_washing",
  "label": "Pressure Washing & Soft Wash",
  "version": "0.1.0",
  "mode": "test",
  "jobTypes": [
    {
      "id": "flat_concrete",
      "label": "Flat concrete (driveway, patio, sidewalk)",
      "unit": "sqft",
      "rate": 700.0,
      "materialCostPerUnit": 0.02,
      "setupMinutes": 20.0
    },
    {
      "id": "house_soft_wash",
      "label": "House wash (soft wash)",
      "unit": "sqft",
      "rate": 900.0,
      "materialCostPerUnit": 0.03,
      "setupMinutes": 30.0
    },
    {
      "id": "roof_soft_wash",
      "label": "Roof soft wash",
      "unit": "sqft",
      "rate": 600.0,
      "materialCostPerUnit": 0.05,
      "setupMinutes": 40.0
    },
    {
      "id": "wood_deck",
      "label": "Wood deck or fence",
      "unit": "sqft",
      "rate": 300.0,
      "materialCostPerUnit": 0.04,
      "setupMinutes": 15.0
    }
  ],
  "modifiers": [
    {
      "id": "condition",
      "label": "Condition",
      "appliesTo": [
        "flat_concrete",
        "house_soft_wash",
        "roof_soft_wash",
        "wood_deck"
      ],
      "options": [
        {
          "id": "light",
          "label": "Light dirt",
          "factor": 1.0
        },
        {
          "id": "heavy",
          "label": "Heavy stains or mildew",
          "factor": 1.35
        }
      ]
    },
    {
      "id": "stories",
      "label": "Stories",
      "appliesTo": [
        "house_soft_wash",
        "roof_soft_wash"
      ],
      "options": [
        {
          "id": "one",
          "label": "1 story",
          "factor": 1.0
        },
        {
          "id": "two",
          "label": "2 stories",
          "factor": 1.25
        },
        {
          "id": "three",
          "label": "3 stories",
          "factor": 1.5
        }
      ]
    }
  ],
  "addons": [
    {
      "id": "oil_stain",
      "label": "Oil stain treatment",
      "minutes": 20.0,
      "cost": 6.0
    },
    {
      "id": "gutter_face",
      "label": "Gutter face brightening",
      "minutes": 45.0,
      "cost": 8.0
    }
  ],
  "calculator": {
    "jobTypes": [
      "flat_concrete",
      "house_soft_wash"
    ],
    "modifiers": [
      "condition",
      "stories"
    ]
  },
  "pricing": {
    "roundTo": 5,
    "rangePct": 0.15
  }
};
