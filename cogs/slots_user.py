import discord
from discord.ext import commands, tasks
import datetime
import asyncio
import uuid
import os
import re
import platform
import requests
import aiohttp
import pytz
from jinja2 import Template

from core.config import (
    CONFIG, CATEGORIES, PING_LIMITS, get_ping_limits,
    ADMIN_LOG_CHANNEL, PING_RESET_ALERT_CHANNEL, bot_start_time,
)
from core.storage import SLOTS_FILE, REVOKED_FILE, load_json, save_json
from core.helpers import parse_duration, dm_user
from core.embeds import timestamp_embed, ping_usage_embed, slot_info_embed
from core.checks import has_role, has_admin_or_role
from core.views import RecoveryView, CustomEmojiView, EmojiModal


class SlotsUser(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def pings(self, ctx):
        slots = load_json(SLOTS_FILE)
        uid = str(ctx.author.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} You do not own an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)
        slot = slots[uid]

        if ctx.channel.id != slot["channel_id"]:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} This command must be run in your slot channel."))
            view.add_item(container)
            return await ctx.send(view=view)

        view = ping_usage_embed(slot["everyone_used"], slot["here_used"], slot)
        await ctx.send(view=view)

    @commands.command()
    async def slotinfo(self, ctx, user: discord.Member = None):
        if user is None:
            user = ctx.author
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} This user does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        channel = self.bot.get_channel(slot["channel_id"])
        await ctx.send(view=slot_info_embed(slot, user, channel))

    @commands.command()
    async def timeleft(self, ctx):
        slots = load_json(SLOTS_FILE)
        uid = str(ctx.author.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} You don't own an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        now = int(datetime.datetime.utcnow().timestamp())
        end = slot["end_ts"]
        seconds_left = end - now

        if seconds_left <= 0:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Your slot has already expired."))
            view.add_item(container)
            return await ctx.send(view=view)

        delta = datetime.timedelta(seconds=seconds_left)
    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"## ⏳ Time Left\nYour slot will expire in **{str(delta)}**."))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Time Tracker"))
        view.add_item(container)
    
        await ctx.send(view=view)

    @commands.command()
    async def slotowners(self, ctx):
        slots = load_json(SLOTS_FILE)
        if not slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} No active slots found."))
            view.add_item(container)
            return await ctx.send(view=view)



        guild = ctx.guild
        elite_owners = []
        standard_owners = []

        for uid, data in slots.items():
            user = guild.get_member(int(uid))
            if not user:
                continue

            if data.get("plan") == "elite":
                elite_owners.append(user.mention)
            elif data.get("plan") == "standard":
                standard_owners.append(user.mention)

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay("## 🟢 Active Slot Owners")
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "__**Elite Slot Owners**__\n" +
                ("\n\n".join(elite_owners) if elite_owners else "None")
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "**__**Standard Slot Owners**__\n" +
                ("\n\n".join(standard_owners) if standard_owners else "None")
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(
                    media="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png?ex=687eabf5&is=687d5a75&hm=bb77ba69d1a20ae25ff58d7d785d77f7a6371f3a1ab634f23f95c4f14198e5c3"
                )
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# Requested by {ctx.author}"
            )
        )
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    async def find(self, ctx, *, keyword: str):
        # Send temporary "searching..." message
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)

        container.add_item(
            discord.ui.TextDisplay(f"🔎 Searching for `{keyword}` in slots...")
        )

        view.add_item(container)

        searching_msg = await ctx.send(view=view)



        slots = load_json(SLOTS_FILE)
        keyword = keyword.lower()
        guild = ctx.guild
        matched_channels = []
        limit_per_channel = 100

        for uid, slot in slots.items():
            channel = guild.get_channel(slot.get("channel_id"))
            if not channel:
                continue

            try:
                async for message in channel.history(limit=limit_per_channel):
                    if keyword in message.content.lower():
                        matched_channels.append(channel)
                        break
            except Exception as e:
                print(f"[Find Error] Channel {channel.id}: {e}")
                continue

        embed = discord.Embed(
            title="📂 Search Results",
            description=f"**Keyword:** `{keyword}`",
            color=discord.Color.green() if matched_channels else discord.Color.red()
        )

        if matched_channels:
            embed.add_field(
                name="Mentioned In Slots:",
                value="\n".join(f"• {ch.mention}" for ch in matched_channels),
                inline=False
            )
        else:
            embed.description += "\nNo slot channels contained this keyword."

        embed.set_thumbnail(url=CONFIG["FIND_COMMAND_EMBED_THUMBNAIL"])
        embed.set_image(url=CONFIG["FIND_COMMAND_EMBED_IMAGE"])
        embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.avatar.url if ctx.author.avatar else None)

        # Send final result as reply
        result_msg = await ctx.reply(embed=embed, mention_author=False)

        # Delete the "searching..." message
        await searching_msg.delete()

        # Wait 90 seconds then delete result
        await asyncio.sleep(90)
        try:
            await result_msg.delete()
        except discord.NotFound:
            pass  # In case it was manually deleted already

    @commands.command()
    async def nuke(self, ctx):
        slots = load_json(SLOTS_FILE)
        uid = str(ctx.author.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} You don't own a slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        slot_channel = self.bot.get_channel(slot["channel_id"])

        if not slot_channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} Your slot channel could not be found."))
            view.add_item(container)
            return await ctx.send(view=view)


        try:
            # Preserve the welcome message
            welcome_msg_id = slot.get("welcome_msg_id")

            def preserve_welcome(msg):
                return msg.id != welcome_msg_id

            await slot_channel.purge(limit=1000, check=preserve_welcome)

            # Confirmation embed in the command channel
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"## {CONFIG['EMOJIS']['tick']} Slot Nuked\nYour slot has been successfully reset."))
            view.add_item(container)
            await ctx.send(view=view, delete_after=5)

        except Exception as e:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"❌ Failed to purge slot: `{str(e)}`"))
            view.add_item(container)
            await ctx.send(view=view)


async def setup(bot):
    await bot.add_cog(SlotsUser(bot))
