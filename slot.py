"""Slot Bot — entry point.

The bot is organised as a small core/ package (shared config, storage, helpers,
embeds, views) plus discord.py cogs in cogs/ and a Flask dashboard in web/.
This file just builds the bot, loads the cogs and runs it.
"""

import warnings
import logging

import discord
from discord.ext import commands

from core.config import CONFIG, intents
from core.views import RecoveryView

# Suppress deprecation warnings from console
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Suppress discord.py and other library INFO logs
logging.getLogger('discord').setLevel(logging.WARNING)
logging.getLogger('discord.http').setLevel(logging.WARNING)
logging.getLogger('discord.gateway').setLevel(logging.WARNING)

bot = commands.Bot(command_prefix="=", intents=intents, help_command=None)

INITIAL_EXTENSIONS = [
    "cogs.slots_admin",
    "cogs.slots_user",
    "cogs.moderation",
    "cogs.utility",
    "cogs.crypto",
    "cogs.communication",
    "cogs.events",
    "cogs.tasks_cog",
]


@bot.event
async def setup_hook():
    for ext in INITIAL_EXTENSIONS:
        await bot.load_extension(ext)
    bot.add_view(RecoveryView())


if __name__ == "__main__":
    bot.run(CONFIG["YOUR_BOT_TOKEN"])
