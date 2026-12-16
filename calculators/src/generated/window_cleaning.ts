// GENERATED from specs/trades/window_cleaning.yaml by calculators/codegen.py. Do not edit.
import type { TradeSpec } from "../engine";

export const windowCleaning: TradeSpec = {
  "trade": "window_cleaning",
  "label": "Window Cleaning",
  "version": "0.1.0",
  "mode": "test",
  "jobTypes": [
    {
      "id": "standard_pane",
      "label": "Standard pane",
      "unit": "pane",
      "rate": 20.0,
      "materialCostPerUnit": 0.05,
      "setupMinutes": 15.0
    },
    {
      "id": "french_pane",
      "label": "French pane (small divided)",
      "unit": "pane",
      "rate": 45.0,
      "materialCostPerUnit": 0.02,
      "setupMinutes": 15.0
    },
    {
      "id": "picture_window",
      "label": "Picture window",
      "unit": "pane",
      "rate": 10.0,
      "materialCostPerUnit": 0.1,
      "setupMinutes": 15.0
    },
    {
      "id": "skylight",
      "label": "Skylight",
      "unit": "pane",
      "rate": 4.0,
      "materialCostPerUnit": 0.2,
      "setupMinutes": 20.0
    }
  ],
  "modifiers": [
    {
      "id": "sides",
      "label": "Sides",
      "appliesTo": [
        "standard_pane",
        "french_pane",
        "picture_window",
        "skylight"
      ],
      "options": [
        {
          "id": "outside",
          "label": "Outside only",
          "factor": 1.0
        },
        {
          "id": "both",
          "label": "Inside and outside",
          "factor": 1.8
        }
      ]
    },
    {
      "id": "stories",
      "label": "Story",
      "appliesTo": [
        "standard_pane",
        "french_pane",
        "picture_window"
      ],
      "options": [
        {
          "id": "one",
          "label": "Ground floor",
          "factor": 1.0
        },
        {
          "id": "two",
          "label": "Second floor",
          "factor": 1.3
        },
        {
          "id": "three",
          "label": "Third floor",
          "factor": 1.7
        }
      ]
    },
    {
      "id": "hard_water",
      "label": "Hard water stains",
      "appliesTo": [
        "standard_pane",
        "french_pane",
        "picture_window"
      ],
      "options": [
        {
          "id": "no",
          "label": "None",
          "factor": 1.0
        },
        {
          "id": "yes",
          "label": "Hard water",
          "factor": 2.0
        }
      ]
    }
  ],
  "addons": [
    {
      "id": "screens",
      "label": "Screen cleaning (per 10)",
      "minutes": 30.0,
      "cost": 1.0
    },
    {
      "id": "tracks",
      "label": "Track detailing (per 10)",
      "minutes": 40.0,
      "cost": 2.0
    }
  ],
  "calculator": {
    "jobTypes": [
      "standard_pane",
      "french_pane",
      "picture_window"
    ],
    "modifiers": [
      "sides",
      "stories"
    ]
  },
  "pricing": {
    "roundTo": 5,
    "rangePct": 0.15
  }
};
