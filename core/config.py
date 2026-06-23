"""Configuration, shared constants, and the discord intents.

Loaded once at startup; imported by everything else in the bot.
"""

import json
import datetime

import discord

# ---------------------------------------------------------------------------
# LOAD CONFIGURATION
# ---------------------------------------------------------------------------

with open('config.json', 'r') as f:
    CONFIG = json.load(f)

intents = discord.Intents.all()

# Track bot start time for uptime calculation
bot_start_time = datetime.datetime.utcnow()

# ---------------------------------------------------------------------------
# CATEGORY ID'S
# ---------------------------------------------------------------------------

CATEGORIES = {
    "elite": CONFIG["CATEGORY_1_ID"],
    "standard": CONFIG["CATEGORY_2_ID"],
    "trial": CONFIG["CATEGORY_2_ID"]  # Assuming trial uses the same category as standard for now
}

# ---------------------------------------------------------------------------
# PING LIMITS
# ---------------------------------------------------------------------------

# Duration-based ping limits: (plan, duration_bucket) -> limits
# duration_bucket: "week" = <= 7 days, "month" = > 7 days
PING_LIMITS = {
    ("elite", "week"):     {"everyone": 2, "here": 2},
    ("elite", "month"):    {"everyone": 2, "here": 3},
    ("standard", "week"):  {"everyone": 1, "here": 2},
    ("standard", "month"): {"everyone": 1, "here": 1},
    ("trial", "week"):     {"everyone": 0, "here": 1},
    ("trial", "month"):    {"everyone": 0, "here": 1},
}


def get_ping_limits(plan: str, dur_seconds: int) -> dict:
    bucket = "week" if dur_seconds <= 7 * 86400 else "month"
    return PING_LIMITS.get((plan, bucket), {"everyone": 0, "here": 1})


# ---------------------------------------------------------------------------
# CHANNEL CONFIGURATION
# ---------------------------------------------------------------------------

PING_RESET_ALERT_CHANNEL = CONFIG["PING_RESET_CHANNEL"]
ADMIN_LOG_CHANNEL = CONFIG["ADMIN_LOG_CHANNEL"]
