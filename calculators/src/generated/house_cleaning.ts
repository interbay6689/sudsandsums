// GENERATED from specs/trades/house_cleaning.yaml by calculators/codegen.py. Do not edit.
import type { TradeSpec } from "../engine";

export const houseCleaning: TradeSpec = {
  "trade": "house_cleaning",
  "label": "House Cleaning",
  "version": "0.1.0",
  "mode": "test",
  "jobTypes": [
    {
      "id": "standard_clean",
      "label": "Standard clean",
      "unit": "sqft",
      "rate": 500.0,
      "materialCostPerUnit": 0.005,
      "setupMinutes": 10.0
    },
    {
      "id": "deep_clean",
      "label": "Deep clean",
      "unit": "sqft",
      "rate": 320.0,
      "materialCostPerUnit": 0.008,
      "setupMinutes": 15.0
    },
    {
      "id": "move_out",
      "label": "Move-out clean",
      "unit": "sqft",
      "rate": 280.0,
      "materialCostPerUnit": 0.01,
      "setupMinutes": 15.0
    },
    {
      "id": "bathroom",
      "label": "Bathroom (each)",
      "unit": "room",
      "rate": 2.0,
      "materialCostPerUnit": 1.5,
      "setupMinutes": 0.0
    }
  ],
  "modifiers": [
    {
      "id": "condition",
      "label": "Home condition",
      "appliesTo": [
        "standard_clean",
        "deep_clean",
        "move_out",
        "bathroom"
      ],
      "options": [
        {
          "id": "tidy",
          "label": "Tidy",
          "factor": 1.0
        },
        {
          "id": "average",
          "label": "Average",
          "factor": 1.15
        },
        {
          "id": "heavy",
          "label": "Heavy buildup",
          "factor": 1.4
        }
      ]
    },
    {
      "id": "first_clean",
      "label": "First clean for this client",
      "appliesTo": [
        "standard_clean",
        "bathroom"
      ],
      "options": [
        {
          "id": "no",
          "label": "Repeat visit",
          "factor": 1.0
        },
        {
          "id": "yes",
          "label": "First visit",
          "factor": 1.3
        }
      ]
    },
    {
      "id": "pets",
      "label": "Pets in home",
      "appliesTo": [
        "standard_clean",
        "deep_clean",
        "move_out"
      ],
      "options": [
        {
          "id": "none",
          "label": "No pets",
          "factor": 1.0
        },
        {
          "id": "some",
          "label": "Pets",
          "factor": 1.1
        }
      ]
    }
  ],
  "addons": [
    {
      "id": "oven",
      "label": "Inside oven",
      "minutes": 30.0,
      "cost": 1.0
    },
    {
      "id": "fridge",
      "label": "Inside fridge",
      "minutes": 30.0,
      "cost": 1.0
    },
    {
      "id": "interior_windows",
      "label": "Interior windows",
      "minutes": 45.0,
      "cost": 0.5
    }
  ],
  "calculator": {
    "jobTypes": [
      "standard_clean",
      "deep_clean",
      "move_out"
    ],
    "modifiers": [
      "condition",
      "pets"
    ]
  },
  "pricing": {
    "roundTo": 5,
    "rangePct": 0.15
  }
};
