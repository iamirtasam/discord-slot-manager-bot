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


class Communication(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def appaccept(self, ctx, member: discord.Member = None, *, staff_role: str = None):
        await ctx.message.delete()

        if ctx.author.id != 1243904627309674620:
            return

        if member is None or staff_role is None:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} **Usage:** `=appaccept @user <role>`\n"
                                                      f"Example: `=appaccept @John Moderator`"))
            view.add_item(container)
            return await ctx.send(view=view)

        tick = CONFIG['EMOJIS']['tick']
        shield = CONFIG['EMOJIS']['shield']
        server_vanity = CONFIG.get("SERVER_VANITY", "")

        # Embed for public channel
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {tick} Application Accepted!"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"{tick} Congratulations {member.mention}!\n"
                f"Your staff application has been **accepted**.\n"
                f"You’ve been welcomed as a **{staff_role}**!"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# {server_vanity} | Staff Application System"
            )
        )
        view.add_item(container)
        await ctx.send(view=view)

        # DM embed
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {tick} You're In!"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"Hi {member.name},\n\n"
                f"{shield} Great news! Your application to become staff has been **accepted**.\n"
                f"You've been welcomed as a **{staff_role}**.\n\n"
                f"Please wait for your role to be manually assigned by an admin.\n\n"
                f"Welcome to the team!"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# {server_vanity} | Staff Application System"
            )
        )
        view.add_item(container)
        try:
            await member.send(view=view)
        except discord.Forbidden:
            await ctx.send(
                f"{CONFIG['EMOJIS']['warning']} Couldn't DM {member.mention}. They might have DMs disabled."
            )

    @commands.command()
    async def appreject(self, ctx, member: discord.Member = None, *, reason: str = None):
        await ctx.message.delete()

        if ctx.author.id != 1243904627309674620:
            return

        if member is None:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} **Usage:** `=appreject @user [optional reason]`"))
            view.add_item(container)
            return await ctx.send(view=view)

        cross = CONFIG['EMOJIS']['cross']
        warning = CONFIG['EMOJIS']['warning']
        server_vanity = CONFIG.get("SERVER_VANITY", "")

        # Embed for public channel
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {cross} Application Reviewed"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"{member.mention}'s application has been reviewed.\n"
                f"Please check your DMs for the result."
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# {server_vanity} | Staff Application System"
            )
        )
        view.add_item(container)
        await ctx.send(view=view)

        # DM embed
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {cross} Application Rejected\n"
                f"Hi {member.name},"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "Thank you for applying to become a staff member.\n"
                "After reviewing your application, we’ve decided **not to move forward** at this time."
            )
        )
        if reason:
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(f"**📌 Reason**\n{reason}")
            
            )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "We appreciate your interest and encourage you to reapply in the future!"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# {server_vanity} | Staff Application System"
            )
        )
        view.add_item(container)
        try:
            await member.send(view=view)
        except discord.Forbidden:
            await ctx.send(
                f"{warning} Couldn't DM {member.mention}. They might have DMs disabled."
            )

    @commands.command(name="dm")
    @commands.has_permissions(administrator=True)
    async def dm_command(self, ctx, user: discord.Member, *, message: str):
        try:
            await ctx.message.delete()
        except:
            pass

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"## 📩 Message from {ctx.guild.name}"))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(f"{message}"))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(f"-# Sent by {ctx.author.display_name}"))

        view.add_item(container)

        try:
            await user.send(view=view)

            confirm = discord.ui.LayoutView()
            c = discord.ui.Container(accent_color=None)
            c.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Message sent to {user.mention}."))
            confirm.add_item(c)
            await ctx.send(view=confirm, delete_after=5)

        except discord.Forbidden:
            fail = discord.ui.LayoutView()
            c = discord.ui.Container(accent_color=None)
            c.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Could not DM {user.mention}. Their DMs are closed."))
            fail.add_item(c)
            await ctx.send(view=fail, delete_after=8)

    @commands.command(name="dmall")
    @commands.has_permissions(administrator=True)
    async def dmall(self, ctx, *, message: str):
        try:
            await ctx.message.delete()
        except:
            pass

        members = [m for m in ctx.guild.members if not m.bot]

        # Send a status message first
        status = discord.ui.LayoutView()
        c = discord.ui.Container(accent_color=None)
        c.add_item(discord.ui.TextDisplay(f"📨 Starting DM broadcast to **{len(members)}** members..."))
        status.add_item(c)
        status_msg = await ctx.send(view=status)

        success = 0
        failed = 0

        for member in members:
            try:
                view = discord.ui.LayoutView()
                container = discord.ui.Container(accent_color=None)
                container.add_item(discord.ui.TextDisplay(f"## 📢 Announcement from {ctx.guild.name}"))
                container.add_item(discord.ui.Separator())
                container.add_item(discord.ui.TextDisplay({message}))
                container.add_item(discord.ui.Separator())
                container.add_item(discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']}"))
                view.add_item(container)
                await member.send(view=view)
                success += 1
            except discord.Forbidden:
                failed += 1
            except Exception:
                failed += 1

            # Delay between each DM to avoid Discord rate limits
            await asyncio.sleep(1.5)

        # Edit the status message with final result
        done = discord.ui.LayoutView()
        c = discord.ui.Container(accent_color=None)
        c.add_item(discord.ui.TextDisplay(
            f"## 📨 Broadcast Complete\n"
            f"**Sent:** {success}\n"
            f"**Failed (DMs closed):** {failed}\n"
            f"**Total:** {len(members)}"
        ))
        done.add_item(c)
        await status_msg.edit(view=done)

        # Log it
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                "📢 DM Broadcast Sent",
                f"By {ctx.author.mention}\nSent: {success} | Failed: {failed}\nMessage: {message[:200]}"
            ))


async def setup(bot):
    await bot.add_cog(Communication(bot))
