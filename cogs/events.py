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
from core.console import C, log, clear_console, print_banner
from web.dashboard import start_dashboard


class Events(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command(self, ctx):
        log_channel = self.bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
        if log_channel:
            await log_channel.send(
                f"`{ctx.author}` used `{ctx.command}` in {ctx.channel.mention} ({ctx.channel.id})"
            )

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return

        slots = load_json(SLOTS_FILE)
        uid = str(message.author.id)

        if uid in slots:
            slot = slots[uid]
            if message.channel.id == slot["channel_id"]:
                if message.author.id != int(uid):
                    # Non-owner message - ignore
                    return

                # Check if slot is held: block sending messages
                if slot.get("held", False):
                    try:
                        await message.delete()
                    except:
                        pass
                    return

                # Check ping abuse:
                content_lower = message.content.lower()
                used_ping = False
                limits = slot.get("ping_limits") or get_ping_limits(slot["plan"], slot.get("end_ts", 0) - slot.get("start_ts", 0))

                # Only count exact mentions (case-insensitive)
                if "@everyone" in message.content:
                    slot["everyone_used"] += 1
                    used_ping = True
                if "@here" in message.content:
                    slot["here_used"] += 1
                    used_ping = True

                # Revoke slot if over limit
                if slot["everyone_used"] > limits["everyone"] or slot["here_used"] > limits["here"]:
                    channel = message.channel
                    user = message.author

                    # Revoke permissions
                    await channel.set_permissions(channel.guild.default_role, overwrite=None)
                    await channel.set_permissions(user,
                        read_messages=True,
                        send_messages=False,
                        mention_everyone=False,
                        view_channel=True,
                        read_message_history=True,
                        add_reactions=False
                    )

                    await channel.set_permissions(channel.guild.me, read_messages=True, send_messages=True)

                    # Deny HiddenRole and VisibleRole
                    role_hidden = channel.guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
                    role_visible = channel.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
                    if role_hidden:
                        await channel.set_permissions(role_hidden, read_messages=False)
                    if role_visible:
                        await channel.set_permissions(role_visible, read_messages=False)

                    # ✅ Remove ACCESS_ROLE_ID from user
                    access_role = channel.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                    if access_role and access_role in user.roles:
                        try:
                            await user.remove_roles(access_role)
                        except Exception as e:
                            print(f"[Auto-Revoke Role Removal Error]: {e}")

                    # Remove Tier Role (standard or elite)
                    try:
                        if slot["plan"] == "standard":
                            role_standard = channel.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                            if role_standard and role_standard in user.roles:
                                await user.remove_roles(role_standard)

                        elif slot["plan"] == "elite":
                            role_elite = channel.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                            if role_elite and role_elite in user.roles:
                                await user.remove_roles(role_elite)

                    except Exception as e:
                        print(f"[Auto-Revoke Tier Role Removal Error]: {e}")



                    # Allow only staff and admins
                    admin_role = discord.utils.get(channel.guild.roles, permissions=discord.Permissions(administrator=True))
                    staff_role = channel.guild.get_role(CONFIG["STAFF_ROLE_ID"])
                    if admin_role:
                        await channel.set_permissions(admin_role, read_messages=True)
                    if staff_role:
                        await channel.set_permissions(staff_role, read_messages=True)

                    # Move to revoked category
                    revoked_category = channel.guild.get_channel(CONFIG["REVOKED_SLOT_CATEGORY_ID"])
                    if revoked_category:
                        await channel.edit(category=revoked_category) #here



                    # Move slot to revoked
                    revoked = load_json(REVOKED_FILE)
                    revoked[uid] = slot
                    save_json(REVOKED_FILE, revoked)

                    slots.pop(uid)
                    save_json(SLOTS_FILE, slots)

                    await channel.send(view=timestamp_embed(
                        f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked",
                        "Your slot was auto-revoked for ping abuse."
                    ))
                    await dm_user(user, f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked", "Your slot was revoked due to ping abuse.", discord.Color.red())

                    log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
                    if log_chan:
                        await log_chan.send(view=timestamp_embed(
                            f"{CONFIG['EMOJIS']['warning']} Auto Revoke",
                            f"Slot for {user.mention} auto-revoked for ping abuse."
                        ))
                    return

                if used_ping:
                    # Delete old sticky ping usage message if it exists
                    try:
                        if "sticky_msg_id" in slot and slot["sticky_msg_id"]:
                            old_msg = await message.channel.fetch_message(slot["sticky_msg_id"])
                            await old_msg.delete()
                    except discord.NotFound:
                        pass  # Message already deleted
                    except Exception as e:
                        print(f"[Sticky Message Delete Error]: {e}")

                    # Create a public thread on the ping message
                    try:
                        thread = await message.create_thread(
                            name="Ping Info",
                            auto_archive_duration=60  # auto-archive in 1 hour
                        )

                        view = ping_usage_embed(slot["everyone_used"], slot["here_used"], slot, mention=message.author.mention)
                        msg = await thread.send(view=view)

                        slot["sticky_msg_id"] = msg.id
                        save_json(SLOTS_FILE, slots)

                    except Exception as e:
                        print(f"[Ping Tracker Thread Error]: {e}")





    @commands.Cog.listener()
    async def on_member_join(self, member):
        slots = load_json(SLOTS_FILE)
        uid = str(member.id)

        if uid in slots:
            slot = slots[uid]
            # Check if the user's channel exists and is hidden (indicating they were not in server during restore)
            channel = self.bot.get_channel(slot["channel_id"])
            if channel and not channel.permissions_for(member).read_messages:
                # User has joined, now grant permissions and role
                await channel.set_permissions(member, read_messages=True, send_messages=True, mention_everyone=True,
                                              embed_links=True, attach_files=True, use_external_emojis=True)

                # Assign role
                role_to_assign = None
                if slot["plan"] == "elite":
                    role_to_assign = member.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                elif slot["plan"] == "standard":
                    role_to_assign = member.guild.get_role(CONFIG["STANDARD_ROLE_ID"])

                if role_to_assign and role_to_assign not in member.roles:
                    await member.add_roles(role_to_assign)
                access_role = member.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                if access_role and access_role not in member.roles:
                    await member.add_roles(access_role)
                # Re-send welcome embed
                try:
                    if slot.get("welcome_msg_id"):
                        old_welcome_msg = await channel.fetch_message(slot["welcome_msg_id"])
                        await old_welcome_msg.delete()
                except discord.NotFound:
                    pass
                except Exception as e:
                    print(f"[Restore Error] Failed to delete old welcome message for {uid} on join: {e}")

                welcome_msg = await channel.send(view=slot_info_embed(slot, member, channel))
                slot["welcome_msg_id"] = welcome_msg.id
                save_json(SLOTS_FILE, slots)

                # DM user about auto-recovery
                await dm_user(member,
                              f"{CONFIG["EMOJIS"]["tick_animated"]} Slot Automatically Recovered!",
                              f"Welcome back! Your slot in {channel.mention} has been automatically recovered and your permissions restored.",
                              discord.Color.green())

                log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
                if log_chan:
                    await log_chan.send(view=timestamp_embed(
                        f"{CONFIG["EMOJIS"]["tick_animated"]} Slot Auto-Recovered",
                        f"Slot for {member.mention} auto-recovered upon joining the server."
                    ))

    @commands.Cog.listener()
    async def on_ready(self):
        clear_console()
        print_banner()

        log("ONLINE",    f"Logged in as {self.bot.user} ({self.bot.user.id})",          C.GREEN)
        log("LATENCY",   f"{round(self.bot.latency * 1000)}ms",                     C.CYAN)
        log("GUILDS",    f"Connected to {len(self.bot.guilds)} server(s)",          C.BLUE)
        log("DASHBOARD", "Web dashboard starting on http://0.0.0.0:25571",     C.MAGENTA)
        log("TASKS",     "Starting background loops...",                        C.YELLOW)
        print(f"{C.DIM}{'-' * 65}{C.RESET}")

        await self.bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=f"{CONFIG['SERVER_VANITY']}"))

        start_dashboard(self.bot)


async def setup(bot):
    await bot.add_cog(Events(bot))
