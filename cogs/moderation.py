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


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def warn(self, ctx, member: discord.Member, *, reason):
        warns = load_json("warns.json")
        uid = str(member.id)
        warns.setdefault(uid, [])

        warns[uid].append({
            "moderator": ctx.author.id,
            "reason": reason,
            "timestamp": datetime.datetime.utcnow().isoformat()
        })
        save_json("warns.json", warns)

        count = len(warns[uid])
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"{CONFIG['EMOJIS']['warning']} Warned {member.mention} for: `{reason}`.\n"
                f"Total warnings: `{count}`"
            )
        )
        view.add_item(container)
        await ctx.send(view=view)

        try:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['warning']} You have been warned"
                )
            )

            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Reason:** {reason}\n"
                    f"Moderator: {ctx.author.mention}"
                )
            )
            view.add_item(container)
            await member.send(view=view)
        except: pass

        log = self.bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
        if log:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['warning']} Member Warned\n\n"
                    f"**Moderator:** {ctx.author.mention}\n"
                    f"**User:** {member.mention}\n"
                    f"**Reason:** {reason}"
                )
            )
            view.add_item(container)
            await log.send(view=view)

        if count == 3:
            await ctx.guild.kick(member, reason="Auto-kick after 3 warnings")
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} {member.mention} has been kicked after 3 warnings."))
            view.add_item(container)
            await ctx.send(view=view)
        elif count == 5:
            await ctx.guild.ban(member, reason="Auto-ban after 5 warnings")
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} {member.mention} has been banned after 5 warnings."))
            view.add_item(container)
            await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def removewarns(self, ctx, member: discord.Member):
        warns = load_json("warns.json")
        if str(member.id) in warns:
            del warns[str(member.id)]
            save_json("warns.json", warns)
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Cleared all warnings for {member.mention}."))
            view.add_item(container)
            await ctx.send(view=view)


        else:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} No warnings found for {member.mention}."))
            view.add_item(container)
            await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def listwarns(self, ctx, member: discord.Member):
        warns = load_json("warns.json").get(str(member.id), [])
        if not warns:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} No warnings for {member.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)

        embed = discord.Embed(title=f"{CONFIG['EMOJIS']['refresh']} Warnings for {member}", color=discord.Color.orange())
        for i, warn in enumerate(warns, 1):
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay("## ⚠️ Warning History"))
            container.add_item(discord.ui.Separator())
            for i, warn in enumerate(warns, start=1):
                container.add_item(
                    discord.ui.TextDisplay(
                        f"**#{i}**\n"
                        f"**Reason:** {warn['reason']}\n"
                        f"**By:** <@{warn['moderator']}>\n"
                        f"**Time:** {warn['timestamp']}"
                    )
                )
                container.add_item(discord.ui.Separator())
            view.add_item(container)
            await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def mute(self, ctx, member: discord.Member, *, reason="No reason provided"):
        mute_role = discord.utils.get(ctx.guild.roles, name="Muted")
        if not mute_role:
            mute_role = await ctx.guild.create_role(name="Muted")
            for ch in ctx.guild.channels:
                await ch.set_permissions(mute_role, send_messages=False, speak=False)

        await member.add_roles(mute_role, reason=reason)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} {member.mention} has been muted.\n**Reason:** {reason}"))
        view.add_item(container)
        await ctx.send(view=view)
        try:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['warning']} You have been muted."
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Reason:** {reason}\n"
                    f"Moderator: {ctx.author.mention}"
                )
            )
            view.add_item(container)
            await member.send(view=view)
        
        except: pass

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def unmute(self, ctx, member: discord.Member):
        mute_role = discord.utils.get(ctx.guild.roles, name="Muted")
        if mute_role and mute_role in member.roles:
            await member.remove_roles(mute_role)
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} {member.mention} has been unmuted."))
            view.add_item(container)
            await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def tempmute(self, ctx, member: discord.Member, duration: int, *, reason="No reason provided"):
        mute_role = discord.utils.get(ctx.guild.roles, name="Muted")
        if not mute_role:
            mute_role = await ctx.guild.create_role(name="Muted")
            for ch in ctx.guild.channels:
                await ch.set_permissions(mute_role, send_messages=False, speak=False)

        await member.add_roles(mute_role, reason=reason)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} {member.mention} muted for `{duration}` minutes.\nReason: {reason}"))
        view.add_item(container)
        await ctx.send(view=view)



        try:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} You have been temporary muted."))
            view.add_item(container)
            await member.send(view=view)
        except: pass

        await asyncio.sleep(duration * 60)
        await member.remove_roles(mute_role)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def modlog(self, ctx, member: discord.Member):
        warns = load_json("warns.json").get(str(member.id), [])
        if not warns:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} No mod actions found for {member.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)



        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"## {CONFIG['EMOJIS']['staff']} Modlog for {member.display_name}"))
        container.add_item(discord.ui.Separator())
        for i, warn in enumerate(warns, start=1):
            container.add_item(
                discord.ui.TextDisplay(
                    f"**#{i}**\n"
                    f"**Reason:** {warn['reason']}\n"
                    f"**By:** <@{warn['moderator']}>\n"
                    f"**Time:** {warn['timestamp']}"
                )
            )
            container.add_item(discord.ui.Separator())
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["MOD_ROLE_ID"])
    async def purge(self, ctx, *args):
        if len(args) == 1 and args[0].isdigit():
            amount = int(args[0])
            await ctx.channel.purge(limit=amount + 1)
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"{CONFIG['EMOJIS']['tick']} Deleted `{amount}` recent messages."
                )
            )
            view.add_item(container)
            await ctx.send(view=view, delete_after=5)
        


        elif len(args) == 2:
            member = await commands.MemberConverter().convert(ctx, args[0])
            amount = int(args[1])
            def check(m): return m.author.id == member.id
            deleted = await ctx.channel.purge(limit=amount + 10, check=check)
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Deleted `{len(deleted)}` messages from {member.mention}."))
            view.add_item(container)
            await ctx.send(view=view, delete_after=5)
        else:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Usage: `=purge <amount>` or `=purge <@user> <amount>`"))
            view.add_item(container)
            await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
    async def kick(self, ctx, member: discord.Member, *, reason="No reason provided"):
        await member.kick(reason=reason)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} Kicked {member.mention}.\nReason: {reason}"))
        view.add_item(container)
        await ctx.send(view=view)

        try:
            await dm_user(member, "You were kicked", f"You were kicked from `{ctx.guild.name}`.\nReason: {reason}")
        except: pass

    @commands.command()
    @has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
    async def lock(self, ctx, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        role = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
        await channel.set_permissions(role, send_messages=False)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Locked {channel.mention}. Members cannot send messages."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        role = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
        await channel.set_permissions(role, send_messages=True)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Unlocked {channel.mention}. Members can send messages again."))
        view.add_item(container)
        await ctx.send(view=view)


async def setup(bot):
    await bot.add_cog(Moderation(bot))
