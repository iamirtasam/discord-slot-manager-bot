"""Small shared helpers: duration parsing and DM sending."""

import discord

from core.config import CONFIG


def parse_duration(duration: int, unit: str) -> int:
    unit = unit.lower()
    if unit == "d":
        return duration * 86400
    elif unit == "m":
        return duration * 2592000  # 30 days approx
    elif unit == "min":
        return duration * 60
    else:
        raise ValueError("Invalid duration unit. Use 'd', 'm', or 'min'.")


async def dm_user(user: discord.User, title: str, message: str, color=None):
    try:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"## {title}\n{message}"))
        view.add_item(container)
        await user.send(view=view)
    except discord.Forbidden:
        pass
