"""Flat-file JSON storage helpers and the data file paths.

Creates the data/ folder, the slot files and warns.json on first import.
"""

import os
import json

SLOTS_FILE = "data/slots.json"
REVOKED_FILE = "data/revoked_slots.json"

# ---------------------------------------------------------------------------
# DATA FOLDER CONFIGURATION
# ---------------------------------------------------------------------------

os.makedirs("data", exist_ok=True)
for file in [SLOTS_FILE, REVOKED_FILE]:
    if not os.path.exists(file):
        with open(file, "w") as f:
            json.dump({}, f)

if not os.path.exists("warns.json"):
    with open("warns.json", "w") as f:
        json.dump({}, f, indent=4)


def load_json(file):
    with open(file, "r") as f:
        return json.load(f)


def save_json(file, data):
    with open(file, "w") as f:
        json.dump(data, f, indent=4)
