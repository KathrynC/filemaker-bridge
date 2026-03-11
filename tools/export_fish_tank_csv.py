#!/usr/bin/env python3
"""Export Fish Tank Pelts to FileMaker-compatible CSVs.

This script processes the JSON artifacts from DeepSeek and Qwen pelting runs
and generates CSV files for the FishTank nest architecture as defined in
docs/plans/fish-tank-nest-design.md.

Usage:
    python tools/export_fish_tank_csv.py
"""

import csv
import json
import re
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent
FISH_TANK_BASE = ROOT_DIR / "artifacts" / "data" / "fish_tank"
OUT_DIR = ROOT_DIR / "artifacts" / "data" / "fm_import"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Define fields from the plan (plus FM standard fields)
PELT_FIELDS = [
    "PrimaryKey", "CreationTimestamp", "CreatedBy", "ModificationTimestamp", "ModifiedBy",
    "pelt_id", "source_domain", "source_category", "source_name", "model_version",
    "prompt", "response", "token_count", "elapsed_seconds", "timestamp",
    "response_path", "curated", "quality_score", "surprise_score"
]

def process_model(model_slug: str, table_name: str):
    """Process all JSON artifacts in a model's folder and write to a CSV."""
    model_dir = FISH_TANK_BASE / model_slug
    if not model_dir.exists():
        print(f"Directory {model_dir} not found. Skipping.")
        return

    out_path = OUT_DIR / f"{table_name}.csv"
    print(f"Exporting {table_name} to {out_path}...")

    count = 0
    with open(out_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=PELT_FIELDS, quoting=csv_all_quoting())
        writer.writeheader()

        # Iterate over all JSON files (excluding manifests)
        for json_path in model_dir.glob("*.json"):
            if json_path.name in ["manifest.json", "seed_manifest.json"]:
                continue

            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                print(f"Error reading {json_path}: {e}")
                continue

            # Map JSON to CSV fields
            row = {
                "PrimaryKey": "", # Auto-populated by FM
                "CreationTimestamp": "",
                "CreatedBy": "",
                "ModificationTimestamp": "",
                "ModifiedBy": "",
                "pelt_id": data.get("item_id", ""),
                "source_domain": "seed" if data.get("item_id", "").startswith("seed_") else "literary",
                "source_category": infer_category(data),
                "source_name": data.get("variety_name") or data.get("title") or data.get("item_id", ""),
                "model_version": data.get("model", ""),
                "prompt": data.get("prompt", ""),
                "response": data.get("response", ""),
                "token_count": data.get("raw_meta", {}).get("eval_count", 0),
                "elapsed_seconds": data.get("elapsed_seconds", 0),
                "timestamp": data.get("timestamp", ""),
                "response_path": str(json_path.relative_to(ROOT_DIR)),
                "curated": "no",
                "quality_score": 0,
                "surprise_score": 0
            }
            writer.writerow(row)
            count += 1

    print(f"Done. Processed {count} records.")

def infer_category(data):
    """Infer the category of the pelt."""
    item_id = data.get("item_id", "")
    if item_id.startswith("seed_"):
        # seed_tomato_... -> tomato
        parts = item_id.split("_")
        if len(parts) >= 2:
            return parts[1]
    return data.get("plant_type", "")

def csv_all_quoting():
    """Returns a quoting strategy that quotes everything (better for FM import)."""
    return csv.QUOTE_ALL

if __name__ == "__main__":
    # Qwen
    process_model("qwen3-coder_480b-cloud", "QwenPelts")
    # DeepSeek
    process_model("deepseek-v3_1_671b-cloud", "DeepSeekPelts")
    # Also check other local models if they exist
    process_model("deepseek-r1_8b", "DeepSeekR1_8BPelts")
