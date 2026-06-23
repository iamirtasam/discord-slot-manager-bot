"""Components V2 view builders shared across the bot."""

import datetime

import discord

from core.config import CONFIG, get_ping_limits


def timestamp_embed(title, description, color=None):
    now_str = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"## {title}\n{description}"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(f"-# {now_str}"))
    view.add_item(container)
    return view


def ping_usage_embed(everyone_used, here_used, slot_data, mention=None):
    limits = slot_data.get("ping_limits") or get_ping_limits(slot_data["plan"], slot_data.get("end_ts", 0) - slot_data.get("start_ts", 0))
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    text = ""
    if mention:
        text += f"{mention}\n"
    text += (
        f"Pings used: **`@everyone`** `{everyone_used}/{limits['everyone']}` | **`@here`** `{here_used}/{limits['here']}`\n"
        f"Must use https://discord.com/channels/1479922213997121660/1481585857969262652 for secure purchases."
    )
    container.add_item(discord.ui.TextDisplay(text))
    view.add_item(container)
    return view


def slot_info_embed(slot_data, user, channel):
    limits = slot_data.get("ping_limits") or get_ping_limits(slot_data["plan"], slot_data.get("end_ts", 0) - slot_data.get("start_ts", 0))
    start_dt = datetime.datetime.fromtimestamp(slot_data['start_ts'])
    end_dt = datetime.datetime.fromtimestamp(slot_data['end_ts'])

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"## {CONFIG['EMOJIS']['arrow']} ┃ Slot Information"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
        f"**Channel Owner**\n{user.mention} **(`{user.id}`)**\n\n"
        f"**Slot Channel**\n{channel.mention if channel else 'Unknown'}\n\n"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
        f"**Started on**\n{start_dt.strftime('**%A, %B %d, %Y at %I:%M %p IST**')}\n\n"
        f"**Expires on**\n{end_dt.strftime('**%A, %B %d, %Y at %I:%M %p IST**')}\n\n"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
        f"**Pings**\n> `{limits['everyone']}`× **`@everyone`**\n> `{limits['here']}`× **`@here`**\n\n"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
        f"**Important**\n```\n- Follow and respect the slot terms\n- Ping abuse will cause automatic revocation\n```"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Thanks for Choosing us!"))
    view.add_item(container)
    return view
