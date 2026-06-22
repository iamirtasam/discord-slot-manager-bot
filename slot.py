import discord
from discord.ext import commands, tasks
from discord.ui import View, Button, Modal, TextInput
import platform
import json
import os
import datetime
import pytz
import asyncio
import uuid
import requests
import aiohttp
import re
from jinja2 import Template
import threading
import warnings
from flask import Flask, render_template, jsonify
from flask_cors import CORS

# Suppress deprecation warnings from console
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Suppress discord.py and other library INFO logs
import logging
logging.getLogger('discord').setLevel(logging.WARNING)
logging.getLogger('discord.http').setLevel(logging.WARNING)
logging.getLogger('discord.gateway').setLevel(logging.WARNING)

# ===========================================================================
# ANSI COLOR CODES
# ===========================================================================

class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    CYAN    = "\033[96m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    RED     = "\033[91m"
    MAGENTA = "\033[95m"
    BLUE    = "\033[94m"
    WHITE   = "\033[97m"
    DIM     = "\033[2m"

def log(action: str, detail: str = "", color: str = C.GREEN):
    now = datetime.datetime.now().strftime("%H:%M:%S")
    tag = f"{C.DIM}[{C.RESET}{C.WHITE}{now}{C.RESET}{C.DIM}]{C.RESET}"
    print(f"{tag} {color}{C.BOLD}{action}{C.RESET} {C.DIM}{detail}{C.RESET}")

def clear_console():
    os.system('cls' if os.name == 'nt' else 'clear')

def print_banner():
    banner = f"""
{C.CYAN}{C.BOLD}
 ███████╗██╗      ██████╗ ████████╗    ██████╗  ██████╗ ████████╗
 ██╔════╝██║     ██╔═══██╗╚══██╔══╝    ██╔══██╗██╔═══██╗╚══██╔══╝
 ███████╗██║     ██║   ██║   ██║       ██████╔╝██║   ██║   ██║   
 ╚════██║██║     ██║   ██║   ██║       ██╔══██╗██║   ██║   ██║   
 ███████║███████╗╚██████╔╝   ██║       ██████╔╝╚██████╔╝   ██║   
 ╚══════╝╚══════╝ ╚═════╝    ╚═╝       ╚═════╝  ╚═════╝    ╚═╝   
{C.RESET}{C.DIM}{'─' * 65}{C.RESET}
"""
    print(banner)


# ===========================================================================
# LOAD CONFIGURATION
# ===========================================================================


with open('config.json', 'r') as f:
    CONFIG = json.load(f)

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="=", intents=intents, help_command=None)


# Track bot start time for uptime calculation
bot_start_time = datetime.datetime.utcnow()


# ===========================================================================
# FLASK WEB DASHBOARD SETUP
# ===========================================================================

app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

# Global variable to store bot reference for Flask routes
bot_instance = None

@app.route("/")
def dashboard():
    return render_template("dashboard.html")

@app.route("/api/stats")
def api_stats():
    try:
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)
        
        total_active = len(slots)
        total_revoked = len(revoked)
        
        plan_counts = {"elite": 0, "standard": 0, "trial": 0}
        for slot in slots.values():
            plan = slot.get("plan", "standard")
            if plan in plan_counts:
                plan_counts[plan] += 1
        
        return jsonify({
            "total_active": total_active,
            "total_revoked": total_revoked,
            "plan_counts": plan_counts
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/slots")
def api_slots():
    try:
        slots = load_json(SLOTS_FILE)
        slot_list = []
        
        for uid, slot in slots.items():
            try:
                user = bot_instance.get_user(int(uid)) if bot_instance else None
                channel = bot_instance.get_channel(slot.get("channel_id")) if bot_instance else None
                
                start_dt = datetime.datetime.fromtimestamp(slot.get("start_ts", 0))
                end_dt = datetime.datetime.fromtimestamp(slot.get("end_ts", 0))
                
                slot_info = {
                    "user_id": uid,
                    "username": user.display_name if user else f"User {uid}",
                    "channel_name": channel.name if channel else "Unknown Channel",
                    "plan": slot.get("plan", "standard"),
                    "start_date": start_dt.strftime("%Y-%m-%d %H:%M"),
                    "end_date": end_dt.strftime("%Y-%m-%d %H:%M"),
                    "everyone_used": slot.get("everyone_used", 0),
                    "here_used": slot.get("here_used", 0),
                    "held": slot.get("held", False),
                    "recovery_key": slot.get("recovery_key", "N/A")
                }
                slot_list.append(slot_info)
            except Exception as e:
                print(f"Error processing slot for user {uid}: {e}")
                continue
        
        return jsonify(slot_list)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/revoked-slots")
def api_revoked_slots():
    try:
        revoked = load_json(REVOKED_FILE)
        revoked_list = []
        
        for uid, slot in revoked.items():
            try:
                user = bot_instance.get_user(int(uid)) if bot_instance else None
                
                start_dt = datetime.datetime.fromtimestamp(slot.get("start_ts", 0))
                end_dt = datetime.datetime.fromtimestamp(slot.get("end_ts", 0))
                
                slot_info = {
                    "user_id": uid,
                    "username": user.display_name if user else f"User {uid}",
                    "plan": slot.get("plan", "standard"),
                    "start_date": start_dt.strftime("%Y-%m-%d %H:%M"),
                    "end_date": end_dt.strftime("%Y-%m-%d %H:%M"),
                    "recovery_key": slot.get("recovery_key", "N/A")
                }
                revoked_list.append(slot_info)
            except Exception as e:
                print(f"Error processing revoked slot for user {uid}: {e}")
                continue
        
        return jsonify(revoked_list)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/warnings")
def api_warnings():
    try:
        if os.path.exists("warns.json"):
            with open("warns.json", "r") as f:
                warns_data = json.load(f)
        else:
            warns_data = {}
        
        warnings_list = []
        
        for uid, user_warns in warns_data.items():
            try:
                user = bot_instance.get_user(int(uid)) if bot_instance else None
                warning_count = len(user_warns) if isinstance(user_warns, list) else len(user_warns.get("warnings", []))
                
                warning_info = {
                    "user_id": uid,
                    "username": user.display_name if user else f"User {uid}",
                    "warning_count": warning_count,
                    "warnings": user_warns if isinstance(user_warns, list) else user_warns.get("warnings", [])
                }
                warnings_list.append(warning_info)
            except Exception as e:
                print(f"Error processing warnings for user {uid}: {e}")
                continue
        
        return jsonify(warnings_list)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/bot-status")
def api_bot_status():
    try:
        if bot_instance:
            latency = round(bot_instance.latency * 1000, 2)  # Convert to ms
            guild_count = len(bot_instance.guilds)
            user_count = sum(guild.member_count for guild in bot_instance.guilds)
            
            # Calculate uptime
            uptime_seconds = (datetime.datetime.utcnow() - bot_start_time).total_seconds()
            uptime_str = str(datetime.timedelta(seconds=int(uptime_seconds)))
            
            return jsonify({
                "status": "online",
                "latency": latency,
                "guild_count": guild_count,
                "user_count": user_count,
                "uptime": uptime_str,
                "bot_name": bot_instance.user.name,
                "bot_id": str(bot_instance.user.id)
            })
        else:
            return jsonify({"status": "offline", "error": "Bot not initialized"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/slot-details/<user_id>")
def api_slot_details(user_id):
    try:
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)
        
        slot = slots.get(user_id) or revoked.get(user_id)
        if not slot:
            return jsonify({"error": "Slot not found"}), 404
        
        user = bot_instance.get_user(int(user_id)) if bot_instance else None
        channel = bot_instance.get_channel(slot.get("channel_id")) if bot_instance else None
        
        # Get warning history for this user
        warns_data = {}
        if os.path.exists("warns.json"):
            with open("warns.json", "r") as f:
                warns_data = json.load(f)
        
        user_warnings = warns_data.get(user_id, [])
        
        slot_details = {
            "user_id": user_id,
            "username": user.display_name if user else f"User {user_id}",
            "avatar_url": str(user.avatar.url) if user and user.avatar else None,
            "user_created_at": user.created_at.isoformat() if user else None,
            "channel_id": slot.get("channel_id"),
            "channel_name": channel.name if channel else "Unknown Channel",
            "plan": slot.get("plan", "standard"),
            "start_date": datetime.datetime.fromtimestamp(slot.get("start_ts", 0)).strftime("%Y-%m-%d %H:%M:%S"),
            "end_date": datetime.datetime.fromtimestamp(slot.get("end_ts", 0)).strftime("%Y-%m-%d %H:%M:%S"),
            "everyone_used": slot.get("everyone_used", 0),
            "here_used": slot.get("here_used", 0),
            "held": slot.get("held", False),
            "recovery_key": slot.get("recovery_key", "N/A"),
            "is_revoked": user_id in revoked,
            "warnings": user_warnings,
            "warning_count": len(user_warnings) if isinstance(user_warnings, list) else len(user_warnings.get("warnings", []))
        }
        
        return jsonify(slot_details)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/analytics")
def api_analytics():
    try:
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)
        
        # Calculate various analytics
        now = datetime.datetime.utcnow().timestamp()
        
        # Slot creation trends (last 30 days)
        creation_data = {}
        for slot in list(slots.values()) + list(revoked.values()):
            created_date = datetime.datetime.fromtimestamp(slot.get("start_ts", 0)).strftime("%Y-%m-%d")
            creation_data[created_date] = creation_data.get(created_date, 0) + 1
        
        # Ping usage analytics
        total_everyone_pings = sum(slot.get("everyone_used", 0) for slot in slots.values())
        total_here_pings = sum(slot.get("here_used", 0) for slot in slots.values())
        
        # Average slot lifespan
        completed_slots = []
        for slot in revoked.values():
            if slot.get("start_ts") and slot.get("end_ts"):
                lifespan = slot["end_ts"] - slot["start_ts"]
                completed_slots.append(lifespan)
        
        avg_lifespan = sum(completed_slots) / len(completed_slots) if completed_slots else 0
        avg_lifespan_days = avg_lifespan / 86400  # Convert to days
        
        # Expiring soon (next 24 hours)
        expiring_soon = []
        for uid, slot in slots.items():
            if slot.get("end_ts", 0) - now <= 86400:  # 24 hours
                expiring_soon.append(uid)
        
        return jsonify({
            "creation_trends": creation_data,
            "ping_usage": {
                "total_everyone": total_everyone_pings,
                "total_here": total_here_pings
            },
            "average_lifespan_days": round(avg_lifespan_days, 2),
            "expiring_soon_count": len(expiring_soon),
            "expiring_soon_users": expiring_soon
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/users")
def api_users():
    try:
        if not bot_instance or not bot_instance.guilds:
            return jsonify({"error": "Bot not connected to any guilds"}), 500
        
        # Assuming the bot is in one main guild, or you want the first one
        guild = bot_instance.guilds[0] 
        
        users_list = []
        
        # Load existing slot and warning data for cross-referencing
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)
        warns_data = {}
        if os.path.exists("warns.json"):
            with open("warns.json", "r") as f:
                warns_data = json.load(f)
        
        # Iterate through ALL members of the guild
        for member in guild.members:
            # Skip bots if you only want human users
            if member.bot:
                continue
                
            user_id = str(member.id)
            has_slot = user_id in slots
            has_revoked_slot = user_id in revoked
            warnings = warns_data.get(user_id, [])
            warning_count = len(warnings) if isinstance(warnings, list) else len(warnings.get("warnings", []))
            
            user_info = {
                "user_id": user_id,
                "username": member.display_name,
                "discriminator": member.discriminator,
                "avatar_url": str(member.avatar.url) if member.avatar else None,
                "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                "roles": [role.name for role in member.roles if role.name != "@everyone"],
                "has_active_slot": has_slot,
                "has_revoked_slot": has_revoked_slot,
                "warning_count": warning_count,
                "status": str(member.status)
            }
            users_list.append(user_info)
        
        return jsonify(users_list)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/logs")
def api_logs():
    try:
        # This would require implementing a logging system
        # For now, return a placeholder
        logs = [
            {
                "timestamp": datetime.datetime.utcnow().isoformat(),
                "action": "slot_created",
                "user": "User#1234",
                "details": "Created elite slot for 30 days"
            },
            {
                "timestamp": (datetime.datetime.utcnow() - datetime.timedelta(hours=1)).isoformat(),
                "action": "warning_issued",
                "user": "User#5678",
                "details": "Warning issued for spam"
            }
        ]
        return jsonify(logs)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/config")
def api_config():
    try:
        # Return non-sensitive configuration data
        config_data = {
            "server_vanity": CONFIG.get("SERVER_VANITY", "Unknown"),
            "ping_limits": PING_LIMITS,
            "categories": CATEGORIES,
            "emojis": CONFIG.get("EMOJIS", {})
        }
        return jsonify(config_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/system-info")
def api_system_info():
    try:
        import psutil
        import sys
        
        # Get system information
        memory_info = psutil.virtual_memory()
        disk_info = psutil.disk_usage('/')
        
        # Get file sizes
        slots_size = os.path.getsize(SLOTS_FILE) if os.path.exists(SLOTS_FILE) else 0
        revoked_size = os.path.getsize(REVOKED_FILE) if os.path.exists(REVOKED_FILE) else 0
        warns_size = os.path.getsize("warns.json") if os.path.exists("warns.json") else 0
        
        system_info = {
            "python_version": sys.version,
            "memory_usage": {
                "total": memory_info.total,
                "available": memory_info.available,
                "percent": memory_info.percent
            },
            "disk_usage": {
                "total": disk_info.total,
                "free": disk_info.free,
                "percent": (disk_info.used / disk_info.total) * 100
            },
            "file_sizes": {
                "slots_json": slots_size,
                "revoked_json": revoked_size,
                "warns_json": warns_size
            }
        }
        return jsonify(system_info)
    except ImportError:
        # psutil not available
        return jsonify({"error": "System monitoring not available"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def run_flask():
    """Run Flask in a separate thread"""
    import logging
    log_flask = logging.getLogger('werkzeug')
    log_flask.setLevel(logging.ERROR)  # Suppress Flask startup/request logs
    app.run(host="0.0.0.0", port=25571, debug=False, use_reloader=False)

# ===========================================================================
# ORIGINAL BOT CODE CONTINUES BELOW
# ===========================================================================



if not os.path.exists("warns.json"):
    with open("warns.json", "w") as f:
        json.dump({}, f, indent=4)




# ===========================================================================
# CATEGPRY ID'S
# ===========================================================================

CATEGORIES = {
    "elite": CONFIG["CATEGORY_1_ID"],
    "standard": CONFIG["CATEGORY_2_ID"],
    "trial": CONFIG["CATEGORY_2_ID"] # Assuming trial uses the same category as standard for now
}

# ===========================================================================
# PING LIMITS
# ===========================================================================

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

# ===========================================================================
# ROLES CONFIGURATION
# ===========================================================================

def has_role(role_id):
    def predicate(ctx):
        return discord.utils.get(ctx.author.roles, id=role_id) or ctx.author.guild_permissions.administrator
    return commands.check(predicate)


# ===========================================================================
# CHANNEL CONFIGURATION
# ===========================================================================

PING_RESET_ALERT_CHANNEL = CONFIG["PING_RESET_CHANNEL"]
ADMIN_LOG_CHANNEL = CONFIG["ADMIN_LOG_CHANNEL"]

SLOTS_FILE = "data/slots.json"
REVOKED_FILE = "data/revoked_slots.json"

# ===========================================================================
# DATA FOLDER CONFIGURATION
# ===========================================================================

os.makedirs("data", exist_ok=True)
for file in [SLOTS_FILE, REVOKED_FILE]:
    if not os.path.exists(file):
        with open(file, "w") as f:
            json.dump({}, f)

def load_json(file):
    with open(file, "r") as f:
        return json.load(f)

def save_json(file, data):
    with open(file, "w") as f:
        json.dump(data, f, indent=4)

def timestamp_embed(title, description, color=None):
    now_str = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"## {title}\n{description}"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(f"-# {now_str}"))
    view.add_item(container)
    return view


def has_admin_or_role(role_id_key):
    async def predicate(ctx):
        if ctx.author.guild_permissions.administrator:
            return True

        role_id = CONFIG.get(role_id_key)
        if role_id:
            role = ctx.guild.get_role(role_id)
            if role and role in ctx.author.roles:
                return True

        raise commands.MissingPermissions(["administrator or specific role"])
    return commands.check(predicate)



# ===========================================================================
# RECOVERY MODAL
# ===========================================================================

class RecoveryModal(discord.ui.Modal, title="🔐 Tier Recovery • Slot Key"):
    recovery_key = discord.ui.TextInput(
        label="Private Slot Key",
        placeholder="Enter your unique slot recovery key here",
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        entered_key = self.recovery_key.value.strip()
        slots = load_json(SLOTS_FILE)

        matched_uid = None
        for uid, slot in slots.items():
            if slot.get("recovery_key") == entered_key:
                matched_uid = uid
                break

        if not matched_uid:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['cross']} Invalid or expired recovery key.", ephemeral=True)

        old_user = interaction.guild.get_member(int(matched_uid))
        new_user = interaction.user

        if str(new_user.id) in slots:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['warning']} You already own a slot.", ephemeral=True)

        channel = bot.get_channel(slots[matched_uid]["channel_id"])
        if not channel:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['warning']} Slot channel not found.", ephemeral=True)

        await channel.set_permissions(old_user, overwrite=None)
        await channel.set_permissions(new_user, read_messages=True, send_messages=True, mention_everyone=True,
                                      embed_links=True, attach_files=True, use_external_emojis=True)

        try:
            old_msg = await channel.fetch_message(slots[matched_uid].get("welcome_msg_id"))
            await old_msg.delete()
        except:
            pass

        new_welcome = await channel.send(view=slot_info_embed(slots[matched_uid], new_user, channel))

        # Transfer all roles (excluding @everyone and managed roles)
        guild = interaction.guild
        old_member = guild.get_member(int(matched_uid))
        new_member = interaction.user

        if old_member:
            transferable_roles = [
                role for role in old_member.roles
                if role != guild.default_role and not role.managed
            ]

            if transferable_roles:
                try:
                    await new_member.add_roles(*transferable_roles, reason="Slot recovery - role transfer")
                    await old_member.remove_roles(*transferable_roles, reason="Slot recovery - role cleanup")
                except Exception as e:
                    print(f"[Recovery Role Transfer Error]: {e}")

        

        # Assign role
        plan = slots[matched_uid]["plan"]
        if plan == "standard":
            role = interaction.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
        elif plan == "elite":
            role = interaction.guild.get_role(CONFIG["ELITE_ROLE_ID"])
        else:
            role = None
        if role:
            try:
                await new_user.add_roles(role)
            except:
                pass
        access_role = interaction.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role:
            try:
                await new_user.add_roles(access_role)
            except:
                pass

        # Rotate new key
        new_key = str(uuid.uuid4()).split("-")[0].upper()

        slots[str(new_user.id)] = slots.pop(matched_uid)
        slots[str(new_user.id)]["welcome_msg_id"] = new_welcome.id
        slots[str(new_user.id)]["recovery_key"] = new_key
        save_json(SLOTS_FILE, slots)

        await interaction.response.send_message(f"{CONFIG['EMOJIS']['tick_animated']} Slot successfully recovered!", ephemeral=True)
        await new_user.send(f"{CONFIG['EMOJIS']['tick_animated']} Your new recovery key: **||`{new_key}`||\nPlease save this securely.")

        log = bot.get_channel(ADMIN_LOG_CHANNEL)
        if log:
            await log.send(view=timestamp_embed(
                "🔐 Slot Recovered",
                f"{new_user.mention} recovered slot from `{entered_key}`."
            ))

class RecoveryView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Recover Slot", style=discord.ButtonStyle.success, custom_id="recover_slot_btn")
    async def recover_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecoveryModal())



# ===========================================================================
# CUSTOM COMMAND CLASS
# ===========================================================================



class EmojiModal(Modal, title="Set Slot Emoji"):
    def __init__(self, user, slot_channel):
        super().__init__()
        self.user = user
        self.slot_channel = slot_channel
        self.emoji_input = TextInput(
            label="Enter Emoji",
            placeholder="e.g. 🔥, 💎",
            max_length=3,
            required=True
        )
        self.add_item(self.emoji_input)

    async def on_submit(self, interaction):
        if interaction.user.id != self.user.id:
            return await interaction.response.send_message("You're not allowed to do this.", ephemeral=True)

        emoji = self.emoji_input.value.strip()
        old_name = self.slot_channel.name

        if "┃" in old_name:
            base_name = old_name.split("┃", 1)[-1]
        else:
            base_name = old_name

        new_name = f"{emoji}┃{base_name}"
        try:
            await self.slot_channel.edit(name=new_name)
            await interaction.response.send_message(f"Slot name updated", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Failed to rename channel: {e}", ephemeral=True)


class CustomEmojiView(View):
    def __init__(self, user, slot_channel):
        super().__init__(timeout=120)
        self.user = user
        self.slot_channel = slot_channel

    @discord.ui.button(label="Set Emoji", style=discord.ButtonStyle.success)
    async def set_emoji_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user.id:
            return await interaction.response.send_message("This button wasn't meant for you.", ephemeral=True)
        await interaction.response.send_modal(EmojiModal(self.user, self.slot_channel))




# ===========================================================================
# LTC ADDRESS CLASS
# ===========================================================================


class CopyLTCAddressButton(discord.ui.View):
    def __init__(self, emoji):
        super().__init__(timeout=None)
        self.emoji = emoji

    @discord.ui.button(label="Copy Address", style=discord.ButtonStyle.secondary, custom_id="copy_ltc_address")
    async def copy_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            content="LTKR7LbKcLG7vkSWf9g7cf9LdfTMfYRXkL",
            ephemeral=True
        )

# ===========================================================================
# PING USAGE EMBED
# ===========================================================================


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

# ===========================================================================
# SLOT INFO EMBED
# ===========================================================================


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

# ===========================================================================
# DURATION PARSING
# ===========================================================================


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


# ===========================================================================
# READY EVENTS
# ===========================================================================


@bot.event
async def on_ready():
    global bot_instance
    bot_instance = bot

    clear_console()
    print_banner()

    log("ONLINE",    f"Logged in as {bot.user} ({bot.user.id})",          C.GREEN)
    log("LATENCY",   f"{round(bot.latency * 1000)}ms",                     C.CYAN)
    log("GUILDS",    f"Connected to {len(bot.guilds)} server(s)",          C.BLUE)
    log("DASHBOARD", "Web dashboard starting on http://0.0.0.0:25571",     C.MAGENTA)
    log("TASKS",     "Starting background loops...",                        C.YELLOW)
    print(f"{C.DIM}{'─' * 65}{C.RESET}")

    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=f"{CONFIG['SERVER_VANITY']}"))

    bot.add_view(RecoveryView())

    check_expired_slots.start()
    daily_ping_reset.start()
    check_expiry_warnings.start()

    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()


# ===========================================================================
# COMMAND EVENTS
# ===========================================================================



@bot.event
async def on_command(ctx):
    log_channel = bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
    if log_channel:
        await log_channel.send(
            f"`{ctx.author}` used `{ctx.command}` in {ctx.channel.mention} ({ctx.channel.id})"
        )

    
# ===========================================================================
# CREATE
# ===========================================================================

    
@bot.command(name="create", aliases=["cr", "c"])
@commands.has_permissions(administrator=True)
async def create(ctx, user: discord.Member, duration: int, unit: str, plan: str, *, slot_name: str):
    plan = plan.lower()
    if plan not in CATEGORIES:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid plan/category.\n"
                                                  f"Valid plans are: `{', '.join(CATEGORIES.keys())}`"  ))
        view.add_item(container)
        return await ctx.send(view=view)

    try:
        dur_seconds = parse_duration(duration, unit)
    except ValueError as e:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(str(e)))
        view.add_item(container)
        return await ctx.send(view=view)

    slots = load_json(SLOTS_FILE)
    revoked = load_json(REVOKED_FILE)

    # Prevent duplicate slots per user
    if str(user.id) in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User already has an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    # Create channel overwrites
    guild = ctx.guild
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),  # Hide for everyone by default
        user: discord.PermissionOverwrite(
            read_messages=True, send_messages=True, mention_everyone=True,
            embed_links=True, attach_files=True, use_external_emojis=True
        ),
        guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),
        guild.get_role(CONFIG["EVERYONE_ROLE_ID"]): discord.PermissionOverwrite(read_messages=False),  # HiddenRole can't view
        guild.get_role(CONFIG["MEMBER_ROLE_ID"]): discord.PermissionOverwrite(read_messages=True, send_messages=False),  # VisibleRole can view only
    }


    category = guild.get_channel(CATEGORIES[plan])
    if not category:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Category ID for `{plan}` not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    
    emoji = "ৎ୭・・" if plan == "elite" else "ৎ୭・・"
    channel_name = f"{emoji}{slot_name}".lower().replace(" ", "-")

    channel = await guild.create_text_channel(channel_name, overwrites=overwrites, category=category)
        # Assign roles based on plan
    try:
        if plan == "standard":
            role_standard = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
            if role_standard:
                await user.add_roles(role_standard)
        elif plan == "elite":
            role_elite = guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role_elite:
                await user.add_roles(role_elite)
        access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role:
            await user.add_roles(access_role)
    except Exception as e:
        print(f"[Role Assignment Error] Could not assign role(s) to {user}: {e}")



    now_ts = int(datetime.datetime.utcnow().timestamp())
    end_ts = now_ts + dur_seconds

    # Save slot data
    slots[str(user.id)] = {
        "recovery_key": str(uuid.uuid4()).split("-")[0].upper(),
        "channel_id": channel.id,
        "start_ts": now_ts,
        "end_ts": end_ts,
        "plan": plan,
        "ping_limits": get_ping_limits(plan, dur_seconds),
        "everyone_used": 0,
        "here_used": 0,
        "held": False,
        "welcome_msg_id": None,
        "sticky_msg_id": None
    }
    save_json(SLOTS_FILE, slots)
    await dm_user(
        user,
        "🔐 Your Recovery Key",
        f"||**`{slots[str(user.id)]['recovery_key']}`**||\nKeep this key safe! It's your only way to recover your slot.",
        color=discord.Color.green()
    )


    # Send welcome embed with timestamps
    welcome_msg = await channel.send(view=slot_info_embed(slots[str(user.id)], user, channel))
    slots[str(user.id)]["welcome_msg_id"] = welcome_msg.id
    save_json(SLOTS_FILE, slots)

    # Send confirmation to ctx
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot created for {user.mention} in {channel.mention}"))
    view.add_item(container)
    await ctx.send(view=view)

    # Log creation in admin channel
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['correct/tick']} Slot Created",
            f"Slot `{channel.name}` created for {user.mention} by {ctx.author.mention}\nPlan: {plan.title()}\nExpires: <t:{end_ts}:F>"
        ))


# ===========================================================================
# NUKE
# ===========================================================================


@bot.command()
async def nuke(ctx):
    slots = load_json(SLOTS_FILE)
    uid = str(ctx.author.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} You don't own a slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = slots[uid]
    slot_channel = bot.get_channel(slot["channel_id"])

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



# ===========================================================================
# RECOVERY PANEL EMBED
# ===========================================================================



@bot.command()
@commands.has_permissions(administrator=True)
async def sendrecoverypanel(ctx):
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(
        f"## {CONFIG['EMOJIS']['staff']} Tier Recovery System\n"
        "If you've lost access to your channel, you can use your **Private Recovery Key** to initiate a recovery.\n\n"
        "**Click the button below to begin the process.**"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay("-# Slot Key System • Recovery Panel"))
    view.add_item(container)
    await ctx.send(view=view)
    await ctx.send(view=RecoveryView())


# ===========================================================================
# REVOKE
# ===========================================================================


@bot.command(name="revoke", aliases=["r", "rev"])
@has_admin_or_role("REVOKE_PERMS_ROLE_ID")
async def revoke(ctx, user: discord.Member, *, reason: str = "No reason provided"):
    slots = load_json(SLOTS_FILE)
    revoked = load_json(REVOKED_FILE)

    uid = str(user.id)
    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = slots[uid]
    # Remove roles based on plan
    try:
        if slot["plan"] == "standard":
            role1 = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
            role2 = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role1: await user.remove_roles(role1)
            if role2: await user.remove_roles(role2)
        elif slot["plan"] == "elite":
            role = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role: await user.remove_roles(role)

        # ✅ Remove ACCESS_ROLE_ID as well
        access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role:
            await user.remove_roles(access_role)
    except Exception as e:
        print(f"[Role Removal Error] Could not remove roles from {user}: {e}")

    channel = bot.get_channel(slot['channel_id'])
    if not channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    # Set permissions: hide from everyone, read-only for user
    # Reset permissions
    await channel.set_permissions(ctx.guild.default_role, overwrite=None)
    await channel.set_permissions(user,
        read_messages=True,
        send_messages=False,
        mention_everyone=False,
        view_channel=True,
        read_message_history=True,
        add_reactions=False
    )

    await channel.set_permissions(ctx.guild.me, read_messages=True, send_messages=True)

    # Deny access to specific roles
    role_hidden = ctx.guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
    role_visible = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
    if role_hidden:
        await channel.set_permissions(role_hidden, read_messages=False)
    if role_visible:
        await channel.set_permissions(role_visible, read_messages=False)

    # Allow only staff role and admins
    admin_role = discord.utils.get(ctx.guild.roles, permissions=discord.Permissions(administrator=True))
    staff_role = ctx.guild.get_role(CONFIG["STAFF_ROLE_ID"])
    if admin_role:
        await channel.set_permissions(admin_role, read_messages=True)
    if staff_role:
        await channel.set_permissions(staff_role, read_messages=True)

    # Move channel to revoked category
    revoked_category = ctx.guild.get_channel(CONFIG["REVOKED_SLOT_CATEGORY_ID"])
    if revoked_category:
        await channel.edit(category=revoked_category) #here



    # Send revoke message in slot channel
    await channel.send(view=timestamp_embed(
        f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked",
        f"Your slot has been revoked by staff.\n\nReason: {reason}"
    ))

    # DM user about revocation
    await dm_user(user, f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked", f"Your slot has been revoked.\nReason: {reason}", discord.Color.red())

    # Move slot data to revoked file
    revoked[uid] = slot
    save_json(REVOKED_FILE, revoked)

    # Remove from active slots
    slots.pop(uid)
    save_json(SLOTS_FILE, slots)

    # Log in admin channel with who revoked
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['error']} Slot Revoked (Manual)",
            f"Slot for {user.mention} revoked by {ctx.author.mention}\nReason: {reason}"
        ))

    
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot revoked for {user.mention}."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# RESTORE/UNREVOKE
# ===========================================================================


@bot.command(name="restore", aliases=["unrevoke", "unr"])
@has_admin_or_role("UNREVOKE_PERMS_ROLE_ID")
async def restore(ctx, user: discord.Member):
    revoked = load_json(REVOKED_FILE)
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in revoked:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No revoked slot found for {user.mention}."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = revoked[uid]
    channel = bot.get_channel(slot["channel_id"])
    if not channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot['everyone_used'] = 0
    slot['here_used'] = 0

    # Restore permissions: allow user to send & mention, default_role can read but not send
    # Reset permissions to default per-plan structure
    # Reset permissions to default per-plan structure
    await channel.set_permissions(ctx.guild.default_role, read_messages=False)

    await channel.set_permissions(user, read_messages=True, send_messages=True, mention_everyone=True,
        embed_links=True, attach_files=True, use_external_emojis=True)

    await channel.set_permissions(ctx.guild.me, read_messages=True, send_messages=True)

    # Update special roles' visibility
    role_hidden = ctx.guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
    role_visible = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
    if role_hidden:
        await channel.set_permissions(role_hidden, read_messages=False)
    if role_visible:
        await channel.set_permissions(role_visible, read_messages=True, send_messages=False)


    # Restore correct category
    target_category_id = CATEGORIES.get(slot["plan"])
    category = ctx.guild.get_channel(target_category_id)
    if category:
        await channel.edit(category=category)

    # Reassign correct user role
    try:
        if slot["plan"] == "standard":
            role_standard = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
            if role_standard and role_standard not in user.roles:
                await user.add_roles(role_standard)
        elif slot["plan"] == "elite":
            role_elite = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role_elite and role_elite not in user.roles:
                await user.add_roles(role_elite)
        
        # ✅ Also assign ACCESS_ROLE_ID
        access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role and access_role not in user.roles:
            await user.add_roles(access_role)
            
    except Exception as e:
        print(f"[Restore Role Error] Couldn't reassign role to {user}: {e}")


    # Move back to active slots
    slots[uid] = slot
    save_json(SLOTS_FILE, slots)

    revoked.pop(uid)
    save_json(REVOKED_FILE, revoked)

    await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['tick']} Slot Restored", f"Slot for {user.mention} has been restored and is now active."))
    await dm_user(user, f"{CONFIG['EMOJIS']['tick']} Slot Restored", "Your slot has been restored and reactivated.", discord.Color.green())

    # Log restore in admin channel
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['refresh']} Slot Restored",
            f"Slot for {user.mention} restored by {ctx.author.mention}"
        ))


    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot restored for {user.mention}."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# HOLD
# ===========================================================================


@bot.command(name="hold", aliases=["h"])
@commands.has_permissions(administrator=True)
async def hold(ctx, user: discord.Member, *, reason: str):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
        view.add_item(container)
        return await ctx.send(view=view)
    slot = slots[uid]

    if slot.get("held"):
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Slot for {user.mention} is already held."))
        view.add_item(container)
        return await ctx.send(view=view)

    channel = bot.get_channel(slot["channel_id"])
    if not channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
        view.add_item(container)
        return await ctx.send(view=view)



    # Remove send perms for user
    await channel.set_permissions(user, send_messages=False)

    slot["held"] = True
    save_json(SLOTS_FILE, slots)

    await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['error']} Slot Held", f"Slot is held.\nReason: {reason}"))
    await dm_user(user, f"{CONFIG['EMOJIS']['error']} Slot Held", f"Your slot has been put on hold.\nReason: {reason}", discord.Color.red())

    # Log hold in admin channel
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['error']} Slot Held",
            f"Slot for {user.mention} held by {ctx.author.mention}\nReason: {reason}"
        ))

    
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot held for {user.mention}."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# GENERATE SLOT KEYS
# ===========================================================================


@bot.command()
@commands.has_permissions(administrator=True)
async def genslotkey(ctx):
    slots = load_json(SLOTS_FILE)
    success_count = 0
    failed_users = []

    for uid in slots:
        try:
            slot_data = slots[uid]  # Always fetch fresh reference

            # Generate key if missing
            if "recovery_key" not in slot_data or not slot_data["recovery_key"]:
                slot_data["recovery_key"] = str(uuid.uuid4()).split("-")[0].upper()

            user = await bot.fetch_user(int(uid))
            await dm_user(
                user,
                "🔐 Your Recovery Key",
                f"||**`{slot_data['recovery_key']}`**||\nKeep this key safe! It's your only way to recover your slot.",
                color=discord.Color.green()
            )
            success_count += 1

        except Exception as e:
            failed_users.append(uid)

    save_json(SLOTS_FILE, slots)  # Save new keys!

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Sent recovery keys to **{success_count}** users.\n"
                                              f"{CONFIG['EMOJIS']['cross']} Failed to send to `{len(failed_users)}` users (DMs off or blocked)."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# UNHOLD
# ===========================================================================



@bot.command(name="unhold", aliases=["unh"])
@commands.has_permissions(administrator=True)
async def unhold(ctx, user: discord.Member):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
        view.add_item(container)
        return await ctx.send(view=view)
    slot = slots[uid]

    if not slot.get("held"):
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Slot for {user.mention} is not held."))
        view.add_item(container)
        return await ctx.send(view=view)

    channel = bot.get_channel(slot["channel_id"])
    if not channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    # Restore send perms for user
    await channel.set_permissions(user, send_messages=True)

    slot["held"] = False
    save_json(SLOTS_FILE, slots)

    await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['tick']} Slot Unheld", "Slot hold removed. You may continue using your slot."))
    await dm_user(user, f"{CONFIG['EMOJIS']['tick']} Slot Unheld", "Your slot hold has been lifted. You may now continue using it.", discord.Color.green())

    # Log unhold in admin channel
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['arrow']} Slot Unheld",
            f"Slot for {user.mention} unheld by {ctx.author.mention}"
        ))

    
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot unheld for {user.mention}."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# PINGS
# ===========================================================================


@bot.command()
async def pings(ctx):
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
    

# ===========================================================================
# SLOTINFO
# ===========================================================================
    
@bot.command()
async def slotinfo(ctx, user: discord.Member = None):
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
    channel = bot.get_channel(slot["channel_id"])
    await ctx.send(view=slot_info_embed(slot, user, channel))


# ===========================================================================
# LOOPS
# ===========================================================================


@tasks.loop(seconds=60)
async def check_expired_slots():
    slots = load_json(SLOTS_FILE)
    now_ts = int(datetime.datetime.utcnow().timestamp())
    to_revoke = []

    for uid, slot in slots.items():
        if not slot.get("held", False) and now_ts > slot["end_ts"]:
            to_revoke.append(uid)

    for uid in to_revoke:
        slot = slots[uid]
        channel = bot.get_channel(slot["channel_id"])
        user = bot.get_user(int(uid))

        # ✅ Remove roles (tier + access)
        guild = channel.guild if channel else None
        if guild and user:
            try:
                if slot["plan"] == "standard":
                    role_std = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                    if role_std and role_std in user.roles:
                        await user.remove_roles(role_std)
                elif slot["plan"] == "elite":
                    role_elite = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                    if role_elite and role_elite in user.roles:
                        await user.remove_roles(role_elite)

                access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                if access_role and access_role in user.roles:
                    await user.remove_roles(access_role)
            except Exception as e:
                print(f"[Slot Expiry Role Removal Error]: {e}")

        # ✅ Notify user
        # ✅ Notify user
        if user:
            await dm_user(
                user,
                f"{CONFIG['EMOJIS']['cancel/cross']} Slot Expired",
                "Your slot on **Nova Slots** has expired and has been deleted. Contact staff to renew.",
                discord.Color.dark_gray()
            )

        # ✅ Log it
        log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['cancel/cross']} Slot Expired & Deleted",
                f"Slot for {user.mention if user else f'User {uid}'} auto-expired and was deleted."
            ))

        # ✅ Delete channel if it still exists
        if channel:
            try:
                await channel.delete()
            except Exception as e:
                print(f"[Channel Delete Error]: {e}")

        # ✅ Remove from slot records
        slots.pop(uid)

    # ✅ Save updated slots file
    save_json(SLOTS_FILE, slots)



@tasks.loop(minutes=60)
async def check_expiry_warnings():
    slots = load_json(SLOTS_FILE)
    now_ts = int(datetime.datetime.utcnow().timestamp())
    warning_threshold = 24 * 3600  # 24 hours in seconds
    warned_users = []

    for uid, slot in slots.items():
        end_ts = slot.get("end_ts", 0)
        if end_ts - now_ts <= warning_threshold and end_ts - now_ts > 0:
            # Skip already warned slots
            if slot.get("warned", False):
                continue

            user = await bot.fetch_user(int(uid))
            channel = bot.get_channel(slot['channel_id'])
            if not channel or not user:
                continue

            # Send warning in slot channel
            await channel.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['warning']} Slot Expiry Warning",
                f"{user.mention}, your slot will expire in less than 24 hours.\nPlease contact the staff to renew."
            ))

            # Send DM warning
            await dm_user(
                user,
                f"{CONFIG['EMOJIS']['warning']} Slot Expiry Warning",
                "Your slot will expire in less than 24 hours. Contact staff if you'd like to renew.",
                discord.Color.orange()
            )

            # Log in admin channel
            log_channel = bot.get_channel(ADMIN_LOG_CHANNEL)
            if log_channel:
                await log_channel.send(view=timestamp_embed(
                    f"{CONFIG['EMOJIS']['warning']} Expiry Warning Sent",
                    f"Sent expiry warning to {user.mention} (`{user.id}`) — {channel.mention}"
                ))

            slot["warned"] = True
            warned_users.append(uid)

            

    if warned_users:
        save_json(SLOTS_FILE, slots)


@tasks.loop(time=datetime.time(hour=22, minute=0, tzinfo=pytz.utc))
async def daily_ping_reset():
    slots = load_json(SLOTS_FILE)
    for uid, slot in slots.items():
        slot["everyone_used"] = 0
        slot["here_used"] = 0


    save_json(SLOTS_FILE, slots)

    alert_chan = bot.get_channel(PING_RESET_ALERT_CHANNEL)
    if alert_chan:
        ACCESS_ROLE_ID = CONFIG["ACCESS_ROLE_ID"]

        embed = discord.Embed(
            title="Slot Pings Reset",
            description=(
                "Hello Merchants! 👋\n\n"
                "The slot pings have been reset. Please be aware and keep track of your slots accordingly."
            ),
            color=0x2c2f33  # Bright green
        )

        
        embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550614668185630/refresh.png?ex=68927265&is=689120e5&hm=28f5084d078d5f65165e63aeff4c665e09bf2d21fa9af2902084828a791b22aa&")
        embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png?ex=68927275&is=689120f5&hm=8bb84c924d812ee7339fb530faf5695cc3e8c7b445070f6b24449100d7f58c6f&")

        
        embed.set_footer(text="Automated Message")

        
        await alert_chan.send(
            content=f"<@&{ACCESS_ROLE_ID}>",  # pings the Access role
            embed=embed
        )



@bot.event
async def on_message(message):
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

                log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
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




    await bot.process_commands(message)


# ===========================================================================
# TRANSFER
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def transfer(ctx, old_user: discord.Member, new_user: discord.Member):
    slots = load_json(SLOTS_FILE)
    uid_old = str(old_user.id)
    uid_new = str(new_user.id)

    if uid_old not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} Old user has no active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    if uid_new in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} New user already has a slot."))
        view.add_item(container)
        return await ctx.send(view=view)


    guild = ctx.guild
    slot_data = slots[uid_old]
    channel = guild.get_channel(slot_data["channel_id"])

    # Update permissions
    if channel:
        try:
            await channel.set_permissions(old_user, overwrite=None)
            await channel.set_permissions(new_user, read_messages=True, send_messages=True, mention_everyone=True,
                                          embed_links=True, attach_files=True, use_external_emojis=True)
        except Exception as e:
            print(f"[Channel Permission Transfer Error]: {e}")

    # Remove old user’s roles
    try:
        roles_to_remove = [
            CONFIG["STANDARD_ROLE_ID"],
            CONFIG["ELITE_ROLE_ID"],
            CONFIG["ACCESS_ROLE_ID"]
        ]
        for rid in roles_to_remove:
            role = guild.get_role(rid)
            if role in old_user.roles:
                await old_user.remove_roles(role)
    except Exception as e:
        print(f"[Old Role Removal Error]: {e}")

    # Add same plan-based roles to new user
    try:
        if slot_data["plan"] == "standard":
            role = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
            if role:
                await new_user.add_roles(role)
        elif slot_data["plan"] == "elite":
            role = guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role:
                await new_user.add_roles(role)

        access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role:
            await new_user.add_roles(access_role)
    except Exception as e:
        print(f"[New Role Assignment Error]: {e}")

    # Transfer data
    slots[uid_new] = slots.pop(uid_old)

    # Generate new recovery key for new user
    new_key = str(uuid.uuid4()).split("-")[0].upper()
    slots[uid_new]["recovery_key"] = new_key
    save_json(SLOTS_FILE, slots)

    # DM the recovery key to new user
    await dm_user(
        new_user,
        "🔐 Your New Recovery Key",
        f"||**`{new_key}`**||\nKeep this key safe! It's your only way to recover your slot.",
        color=discord.Color.green()
    )


    save_json(SLOTS_FILE, slots)

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot successfully transferred from {old_user.mention} to {new_user.mention}."))
    view.add_item(container)
    await ctx.send(view=view)

    # Log to admin channel
    log_chan = bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['correct/tick']} Slot Transferred",
            f"Slot from {old_user.mention} ➜ {new_user.mention}\nChannel: {channel.mention if channel else 'Unknown'}"
        ))


# ===========================================================================
# RENAME
# ===========================================================================
    
@bot.command()
@commands.has_permissions(administrator=True)
async def rename(ctx, user: discord.Member, *, new_name: str):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User does not have an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = slots[uid]
    channel = bot.get_channel(slot["channel_id"])

    if not channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    new_name = new_name.lower().replace(" ", "-")
    await channel.edit(name=new_name)

    await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['rename/pencil']} Slot Renamed", f"Slot has been renamed to `{new_name}` by staff."))
    await dm_user(user, f"{CONFIG['EMOJIS']['rename/pencil']} Slot Renamed", f"Your slot has been renamed to `{new_name}` by the staff.", discord.Color.orange())

    
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Renamed slot for {user.mention} to `{new_name}`."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# MOVE
# ===========================================================================


@bot.command()
@commands.has_permissions(administrator=True)
async def move(ctx, user: discord.Member, new_plan: str):
    new_plan = new_plan.lower()
    if new_plan not in CATEGORIES:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid plan. Choose from: elite, standard"))
        view.add_item(container)
        return await ctx.send(view=view)

    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User does not have an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = slots[uid]
    channel = bot.get_channel(slot["channel_id"])
    new_category = ctx.guild.get_channel(CATEGORIES[new_plan])

    if not channel or not new_category:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Channel or new category not found."))
        view.add_item(container)
        return await ctx.send(view=view)

    await channel.edit(category=new_category)
    slot["plan"] = new_plan
    save_json(SLOTS_FILE, slots)

    await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['refresh']} Slot Moved", f"Your slot has been moved to `{new_plan.title()}` plan."))
    await dm_user(user, f"{CONFIG['EMOJIS']['refresh']} Slot Moved", f"Your slot has been moved to `{new_plan.title()}` plan by staff.", discord.Color.blurple())


    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Moved slot of {user.mention} to `{new_plan.title()}`."))
    view.add_item(container)
    await ctx.send(view=view)

# ===========================================================================
# TIMELEFT
# ===========================================================================

@bot.command()
async def timeleft(ctx):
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


# ===========================================================================
# SLOTSTATS
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def slotstats(ctx):
    slots = load_json(SLOTS_FILE)
    revoked = load_json(REVOKED_FILE)

    total_active = len(slots)
    total_revoked = len(revoked)

    plan_counts = {"elite": 0, "standard": 0, "trial": 0}
    for slot in slots.values():
        plan = slot.get("plan")
        if plan in plan_counts:
            plan_counts[plan] += 1

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.TextDisplay("## 📊 Slot Statistics")
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            f"**Active Slots**\n**{total_active}**\n\n"
            f"**Revoked Slots**\n**{total_revoked}**"
        )
    )
    container.add_item(discord.ui.Separator())
    for plan, count in plan_counts.items():
        container.add_item(
            discord.ui.TextDisplay(
                f"**{plan.title()} Slots**\n**{count}**"
            )
        )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Slot Overview")
    )
    view.add_item(container)
    await ctx.send(view=view)




# ===========================================================================
# RESEND INFO
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def resendinfo(ctx):
    slots = load_json(SLOTS_FILE)
    updated = 0

    for uid, slot in slots.items():
        user = bot.get_user(int(uid))
        channel = bot.get_channel(slot.get("channel_id"))

        if not user or not channel:
            continue

        # Delete old welcome message
        old_welcome_id = slot.get("welcome_msg_id")
        if old_welcome_id:
            try:
                old_msg = await channel.fetch_message(old_welcome_id)
                await old_msg.delete()
            except:
                pass

        # Send new welcome embed
        new_msg = await channel.send(view=slot_info_embed(slot, user, channel))
        slot["welcome_msg_id"] = new_msg.id
        updated += 1

    save_json(SLOTS_FILE, slots)

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.TextDisplay(
            f"## {CONFIG['EMOJIS']['refresh']} Slot Info Refreshed"
        )
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            f"Re-sent welcome/info embeds for **{updated}** active slots."
        )
    )
    view.add_item(container)
    await ctx.send(view=view)


    


# ===========================================================================
# PAUSE
# ===========================================================================


@bot.command()
@has_admin_or_role("PAUSE_PERMS_ROLE_ID")
async def pause(ctx, member: discord.Member, *, reason: str = None):
    slots = load_json(SLOTS_FILE)

    if str(member.id) not in slots:
        return await ctx.send(f"{CONFIG['EMOJIS']['cross']} User does not have a slot.")

    if not reason:
        return await ctx.send(f"{CONFIG['EMOJIS']['warning']} Please provide a reason.\nUsage: `=pause @user <reason>`")

    slot = slots[str(member.id)]
    channel = bot.get_channel(slot["channel_id"])

    if not channel:
        return await ctx.send(f"{CONFIG['EMOJIS']['cross']} Slot channel not found.")

    try:
        await channel.set_permissions(member, overwrite=None)
        await ctx.send(f"{CONFIG['EMOJIS']['tick']} Slot access paused and removed for {member.mention}.")
        # Use default if no reason is provided
        reason_text = reason if reason else "No reason given."

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {CONFIG['EMOJIS']['error']} Slot Paused"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "**This slot has been temporarily paused.**\n"
                "Please refrain from dealing until resumed."
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**📌 Reason**\n{reason_text}"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "-# Please contact staff for further questions."
            )
        )
        view.add_item(container)
        await channel.send(view=view)
        


        # Logging
        log_channel = bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
        if log_channel:
            await log_channel.send(view=timestamp_embed(
                title="Slot Paused",
                description=(
                    f"**User:** {member.mention} (`{member.id}`)\n"
                    f"**Paused by:** {ctx.author.mention} (`{ctx.author.id}`)\n"
                    f"**Reason:** {reason}"
                )
            ))

    except Exception as e:
        await ctx.send(f"{CONFIG['EMOJIS']['cross']} Failed to pause slot: `{e}`")


# ===========================================================================
# RESUME
# ===========================================================================

@bot.command()
@has_admin_or_role("RESUME_PERMS_ROLE_ID")
async def resume(ctx, member: discord.Member):
    slots = load_json(SLOTS_FILE)

    if str(member.id) not in slots:
        return await ctx.send(f"{CONFIG['EMOJIS']['cross']} User does not have a slot.")

    slot = slots[str(member.id)]
    channel = bot.get_channel(slot["channel_id"])

    if not channel:
        return await ctx.send(f"{CONFIG['EMOJIS']['cross']} Slot channel not found.")

    try:
        # Restore permissions
        overwrite = discord.PermissionOverwrite(
            read_messages=True,
            send_messages=True,
            mention_everyone=True,
            embed_links=True,
            attach_files=True,
            use_external_emojis=True
        )
        await channel.set_permissions(member, overwrite=overwrite)

        await ctx.send(f"{CONFIG['EMOJIS']['tick']} Slot resumed and access restored for {member.mention}.")
        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['refresh']} Slot Resumed", "Slot has been resumed by admin. Enjoy your access again!"))


        # Logging
        log_channel = bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
        if log_channel:
            await log_channel.send(view=timestamp_embed(
                title="Slot Resumed",
                description=(
                    f"**User:** {member.mention} (`{member.id}`)\n"
                    f"**Resumed by:** {ctx.author.mention} (`{ctx.author.id}`)"
                )
            ))

    except Exception as e:
        await ctx.send(f"{CONFIG['EMOJIS']['cross']} Failed to resume slot: `{e}`")


# ===========================================================================
# CLEAN
# ===========================================================================
    
@bot.command()
@commands.has_permissions(administrator=True)
async def clean(ctx, user: discord.Member):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} This user does not have a slot record."))
        view.add_item(container)
        return await ctx.send(view=view)

    
    slot = slots[uid]
    channel_id = slot.get("channel_id")
    channel = bot.get_channel(channel_id)

    if channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} The slot channel still exists. Use `=revoke` or `=transfer` if needed."))
        view.add_item(container)
        return await ctx.send(view=view)

    # Channel doesn't exist, clean from file
    slots.pop(uid)
    save_json(SLOTS_FILE, slots)

    # Log in admin channel
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            "🧹 Slot Record Cleaned",
            f"Slot data for {user.mention} was cleaned because their channel no longer exists."
        ))

    
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot data for {user.mention} has been cleaned from records."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# PINGS RESET
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def pingsreset(ctx):
    slots = load_json(SLOTS_FILE)
    updated_count = 0

    for uid, slot in slots.items():
        slot["everyone_used"] = 0
        slot["here_used"] = 0
        channel = bot.get_channel(slot["channel_id"])
        if not channel:
            continue

        try:
            def preserve(msg):
                return msg.id == slot.get("welcome_msg_id")
            await channel.purge(limit=1000, check=lambda m: not preserve(m))
        except Exception:
            pass

        try:
            view = ping_usage_embed(0, 0, slot)
            msg = await channel.send(view=view)
            slot["sticky_msg_id"] = msg.id
            updated_count += 1
        except Exception:
            pass

    save_json(SLOTS_FILE, slots)

    alert_chan = bot.get_channel(PING_RESET_ALERT_CHANNEL)
    if alert_chan:
        # First ping the role so it gets notified
        await alert_chan.send(f"<@&{CONFIG['ACCESS_ROLE_ID']}>")  # Role mention outside embed

        # Then send the embed log
        await alert_chan.send(view=timestamp_embed(
            "> **Manual Ping Reset**",
            f"-# Ping counters for all active slots have been reset manually.\n-# **{updated_count}** slot channels updated."
        ))

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Manual ping reset completed for **{updated_count}** slots."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# SET PINGS
# ===========================================================================

@bot.command(name="setpings")
@commands.has_permissions(administrator=True)
async def setpings(ctx, user: discord.Member, here: int, here_label: str, everyone: int, everyone_label: str):
    """
    Usage: =setpings @user <here_count> here <everyone_count> everyone
    Example: =setpings @John 3 here 1 everyone
    """
    if here_label.lower() != "here" or everyone_label.lower() != "everyone":
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Usage: `=setpings @user <here> here <everyone> everyone`"))
        view.add_item(container)
        return await ctx.send(view=view)

    if here < 0 or everyone < 0:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Ping counts cannot be negative."))
        view.add_item(container)
        return await ctx.send(view=view)

    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} {user.mention} does not have an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)



    slots[uid]["ping_limits"] = {"here": here, "everyone": everyone}
    save_json(SLOTS_FILE, slots)

    channel = bot.get_channel(slots[uid]["channel_id"])
    if channel:
        await channel.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['refresh']} Ping Limits Updated",
            f"Your ping limits have been updated by staff.\n`@here` → `{here}` | `@everyone` → `{everyone}`"
        ))

    await dm_user(user, f"{CONFIG['EMOJIS']['refresh']} Ping Limits Updated",
                  f"Your slot ping limits have been updated.\n`@here` → `{here}` | `@everyone` → `{everyone}`",
                  discord.Color.blurple())

    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['refresh']} Ping Limits Set",
            f"{user.mention}'s pings set by {ctx.author.mention}\n`@here` → `{here}` | `@everyone` → `{everyone}`"
        ))

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Ping limits for {user.mention} set to `{here}x @here` and `{everyone}x @everyone`."))
    view.add_item(container)
    await ctx.send(view=view)




# ===========================================================================
# EXTEND
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def extend(ctx, user: discord.Member, duration: int, unit: str):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} User does not have an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    try:
        dur_seconds = parse_duration(duration, unit)
    except ValueError as e:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(str(e),))
        view.add_item(container)
        return await ctx.send(view=view)

    # Extend the slot
    slot_data = slots[uid]
    slot_data["end_ts"] += dur_seconds
    save_json(SLOTS_FILE, slots)

    # DM the user
    await dm_user(
        user,
        "⏳ Slot Extended",
        f"Your slot has been extended by **{duration} {unit}**.\nNew Expiry: <t:{slot_data['end_ts']}:F>",
        color=discord.Color.green()
    )

    # Send updated welcome embed in the slot channel
    channel = ctx.guild.get_channel(slot_data["channel_id"])
    if channel:
        try:
            new_msg = await channel.send(view=slot_info_embed(slot_data, user, channel))
            slot_data["welcome_msg_id"] = new_msg.id
            save_json(SLOTS_FILE, slots)
        except Exception as e:
            print(f"[Extend Embed Error]: {e}")

    # Confirm to admin
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot for {user.mention} extended by **{duration} {unit}**."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# SLOT OWNERS
# ===========================================================================

@bot.command()
async def slotowners(ctx):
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


# ===========================================================================
# HELP
# ===========================================================================
    
class HelpLayout(discord.ui.LayoutView):
    def __init__(self, ctx):
        super().__init__(timeout=300.0)
        self.ctx = ctx
        self.container = discord.ui.Container(accent_color=None)
        self.setup_main()
        self.add_item(self.container)

    def setup_main(self):
        self.container.clear_items()
        self.container.add_item(discord.ui.TextDisplay(
            f"## {CONFIG['EMOJIS']['message']} NovaSlots Help Menu\n"
            "Please select your help category from the dropdown below."
        ))
        self.container.add_item(discord.ui.Separator())

        # The dropdown goes inside an ActionRow, inside the container
        select_row = discord.ui.ActionRow(
            discord.ui.Select(
                placeholder="Select a help category...",
                options=[
                    discord.SelectOption(label="User Commands", value="user"),
                    discord.SelectOption(label="Moderator Commands", value="mod"),
                    discord.SelectOption(label="Admin Commands", value="admin"),
                ]
            )
        )
        # Attach the callback to the select
        select_row.children[0].callback = self.dropdown_callback
        self.container.add_item(select_row)

    async def dropdown_callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("This isn't for you.", ephemeral=True)

        value = interaction.data['values'][0]
        self.container.clear_items()

        if value == "user":
            self.container.add_item(discord.ui.TextDisplay(
                "## User Commands\n"
                "> - **`=slotinfo [user]`** — View slot info.\n"
                "> - **`=pings`** — View remaining pings.\n"
                "> - **`=timeleft`** — See when your slot expires.\n"
                "> - **`=slotowners`** — View current slot owners.\n"
                "> - **`=nuke`** — Nukes your slot channel.\n"
                "> - **`=tx <txID>`** — Litecoin transaction lookup.\n"
                "> - **`=bal <address>`** — Litecoin address balance.\n"
                "> - **`=whois [user]`** — View user info.\n"
                "> - **`=find <keyword>`** — Search messages in slots.\n"
                "> - **`=calc <expression>`** — Solve math.\n"
                "> - **`=convert <amount> <from> <to>`** — Currency converter."
            ))
        elif value == "mod":
            self.container.add_item(discord.ui.TextDisplay(
                "## Moderator Commands\n"
                "> - **`=warn <user> <reason>`** — Warn user.\n"
                "> - **`=removewarns <user>`** — Clear warnings.\n"
                "> - **`=listwarns <user>`** — Show warnings.\n"
                "> - **`=mute <user>`** / **`=unmute <user>`** — Mute control.\n"
                "> - **`=tempmute <user> <mins> <reason>`** — Temp mute.\n"
                "> - **`=modlog <user>`** — View mod log.\n"
                "> - **`=purge <amount>`** — Delete messages.\n"
                "> - **`=transcript [@user]`** — Save transcript."
            ))
        elif value == "admin":
            self.container.add_item(discord.ui.TextDisplay(
                "## Admin Commands\n"
                "> - **`=create <user> <time> <unit> <plan> <name>`** — Create slot.\n"
                "> - **`=deleteslot @user`** — Deletes a slot of a user.\n"
                "> - **`=revoke <user> <reason>`** — Revoke slot.\n"
                "> - **`=restore <user>`** — Restore slot.\n"
                "> - **`=hold <user>`** / **`=unhold <user>`** — Hold control.\n"
                "> - **`=pause <user>`** / **`=resume <user>`** — Pause control.\n"
                "> - **`=rename <user> <name>`** / **`=move <user> <plan>`**\n"
                "> - **`=transfer <old> <new>`** / **`=extend <user> <time> <unit>`**\n"
                "> - **`=slotstats`** / **`=pingsreset`** / **`=resendinfo`**\n"
                "> - **`=dm @user <message>`** — Send a message to a user.\n"
                "> - **`=dmall <message>`** — Send a message to all the users in the server.\n"
                "> - **`=kick <user>`** / **`=lock`** / **`=unlock`**"
            ))

        self.container.add_item(discord.ui.Separator())
        self.container.add_item(discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Help Panel"))

        # Add the dropdown back
        back_row = discord.ui.ActionRow(
            discord.ui.Select(
                placeholder="Select a help category...",
                options=[
                    discord.SelectOption(label="User Commands", value="user"),
                    discord.SelectOption(label="Moderator Commands", value="mod"),
                    discord.SelectOption(label="Admin Commands", value="admin"),
                ]
            )
        )
        back_row.children[0].callback = self.dropdown_callback
        self.container.add_item(back_row)

        await interaction.response.edit_message(view=self)


@bot.command()
async def help(ctx):
    try:
        await ctx.message.delete()
    except:
        pass
    await ctx.send(view=HelpLayout(ctx))


# ===========================================================================
# APPLICATION ACCEPT
# ===========================================================================

@bot.command()
async def appaccept(ctx, member: discord.Member = None, *, staff_role: str = None):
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
        

# ===========================================================================
# APPLICATION REJECT
# ===========================================================================

@bot.command()
async def appreject(ctx, member: discord.Member = None, *, reason: str = None):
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


# ===========================================================================
# FIND
# ===========================================================================

@bot.command()
async def find(ctx, *, keyword: str):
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

# ===========================================================================
# RESTORE SERVER
# ===========================================================================    

@bot.command()
@commands.has_permissions(administrator=True)
async def restoreserver(ctx):
    guild = ctx.guild
    restored_active = 0
    restored_revoked = 0
    failed = 0

    try:
        slots_data = load_json(SLOTS_FILE)
        revoked_data = load_json(REVOKED_FILE)
    except Exception as e:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"❌ Failed to load backup files.\n```{e}```"))
        view.add_item(container)
        await ctx.send(view=view)
        return

    # Combine all slots for processing, prioritizing active slots if there's overlap
    all_slots = {**revoked_data, **slots_data}

    admin_log_channel = bot.get_channel(ADMIN_LOG_CHANNEL)
    if not admin_log_channel:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay("❌ Admin log channel not found."))
        view.add_item(container)
        await ctx.send(view=view)
        return



    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.TextDisplay(
            "## 🛠️ Starting Server Restore\n"
            "Processing active and revoked slots... This may take a while."
        )
    )
    view.add_item(container)
    await ctx.send(view=view)


    for uid, slot in all_slots.items():
        try:
            user = await bot.fetch_user(int(uid))
            is_revoked = uid in revoked_data

            # Determine target category
            if is_revoked:
                target_category_id = CONFIG["REVOKED_SLOT_CATEGORY_ID"]
            else:
                target_category_id = CATEGORIES.get(slot["plan"])

            category = guild.get_channel(target_category_id)
            if not category:
                print(f"[Restore Error] Category {target_category_id} not found for {uid}.")
                failed += 1
                continue

            # Channel name based on user's current name, or a placeholder if user not found
            emoji = "ৎ୭・・" if slot["plan"] == "elite" else "ৎ୭・・"
            channel_name = f"{emoji}{(user.name if user else uid)}".lower().replace(" ", "-")

            # Overwrites for the channel
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(read_messages=False),  # Hide for everyone by default
                guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            }

            # Apply specific permissions based on slot status (active/revoked)
            if is_revoked:
                # Revoked slot: hide from user, visible only to staff/admins
                if user:
                    overwrites[user] = discord.PermissionOverwrite(read_messages=False, send_messages=False)
                
                staff_role = guild.get_role(CONFIG["STAFF_ROLE_ID"])
                admin_role = discord.utils.get(guild.roles, permissions=discord.Permissions(administrator=True))
                if staff_role: overwrites[staff_role] = discord.PermissionOverwrite(read_messages=True)
                if admin_role: overwrites[admin_role] = discord.PermissionOverwrite(read_messages=True)

            else: # Active slot
                # User-specific permissions
                if user:
                    overwrites[user] = discord.PermissionOverwrite(
                        read_messages=True, send_messages=True, mention_everyone=True,
                        embed_links=True, attach_files=True, use_external_emojis=True
                    )

                # Default roles permissions
                hidden_role = guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
                visible_role = guild.get_role(CONFIG["MEMBER_ROLE_ID"])
                if hidden_role: overwrites[hidden_role] = discord.PermissionOverwrite(read_messages=False)
                if visible_role: overwrites[visible_role] = discord.PermissionOverwrite(read_messages=True, send_messages=False)

            # Check if channel already exists and update, or create new
            channel = guild.get_channel(slot.get("channel_id"))
            if channel:
                await channel.edit(name=channel_name, category=category, overwrites=overwrites)
            else:
                channel = await guild.create_text_channel(channel_name, overwrites=overwrites, category=category)
                slot["channel_id"] = channel.id # Update slot data with new channel ID

            # Handle active slot specific behaviors
            if not is_revoked:
                # Re-send welcome embed
                if user:
                    try:
                        # Delete old welcome message if it exists
                        if slot.get("welcome_msg_id"):
                            old_welcome_msg = await channel.fetch_message(slot["welcome_msg_id"])
                            await old_welcome_msg.delete()
                    except discord.NotFound:
                        pass # Message already deleted
                    except Exception as e:
                        print(f"[Restore Error] Failed to delete old welcome message for {uid}: {e}")

                    welcome_msg = await channel.send(view=slot_info_embed(slot, user, channel))
                    slot["welcome_msg_id"] = welcome_msg.id

                # Assign role if member is in guild
                member = guild.get_member(user.id) if user else None
                if member:
                    role_to_assign = None
                    if slot["plan"] == "elite":
                        role_to_assign = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                    elif slot["plan"] == "standard":
                        role_to_assign = guild.get_role(CONFIG["STANDARD_ROLE_ID"])

                    if role_to_assign and role_to_assign not in member.roles:
                        await member.add_roles(role_to_assign)
                    access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                    if access_role and access_role not in member.roles:
                        await member.add_roles(access_role)
                # If user not in server, send DM about auto-recovery when they join
                elif user and not member:
                    # This part is for future detection when user joins
                    # For now, just ensure channel is hidden and permissions are set correctly
                    pass # The on_member_join event listener would handle this

                restored_active += 1
            else:
                restored_revoked += 1

            # Update the slot data in the correct JSON file
            if is_revoked:
                revoked_data[uid] = slot
            else:
                slots_data[uid] = slot

        except Exception as e:
            print(f"[Restore Error] Processing {uid}: {e}")
            failed += 1

    # Save updated slot files
    save_json(SLOTS_FILE, slots_data)
    save_json(REVOKED_FILE, revoked_data)

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.TextDisplay("## 🛠️ Server Restore Completed")
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            f"{CONFIG['EMOJIS']['tick']} **Active Slots Restored**\n`{restored_active}`\n\n"
            f"{CONFIG['EMOJIS']['tick']} **Revoked Slots Processed**\n`{restored_revoked}`\n\n"
            f"❌ **Failed Entries**\n`{failed}`"
        )
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            "All channels and roles have been restored based on backup data."
        )
    )
    view.add_item(container)
    await ctx.send(view=view)
    await admin_log_channel.send(view=view)


# ===========================================================================
# ON MEMBER JOIN
# ===========================================================================


@bot.event
async def on_member_join(member):
    slots = load_json(SLOTS_FILE)
    uid = str(member.id)

    if uid in slots:
        slot = slots[uid]
        # Check if the user's channel exists and is hidden (indicating they were not in server during restore)
        channel = bot.get_channel(slot["channel_id"])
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

            log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
            if log_chan:
                await log_chan.send(view=timestamp_embed(
                    f"{CONFIG["EMOJIS"]["tick_animated"]} Slot Auto-Recovered",
                    f"Slot for {member.mention} auto-recovered upon joining the server."
                ))


# ===========================================================================
# WARN
# ===========================================================================


@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def warn(ctx, member: discord.Member, *, reason):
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

    log = bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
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




# ===========================================================================
# REMOVE WARNS
# ===========================================================================

@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def removewarns(ctx, member: discord.Member):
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


# ===========================================================================
# LIST WARNS
# ===========================================================================        


@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def listwarns(ctx, member: discord.Member):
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

    

# ===========================================================================
# MUTE
# ===========================================================================


@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def mute(ctx, member: discord.Member, *, reason="No reason provided"):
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


# ===========================================================================
# UNMUTE
# ===========================================================================


@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def unmute(ctx, member: discord.Member):
    mute_role = discord.utils.get(ctx.guild.roles, name="Muted")
    if mute_role and mute_role in member.roles:
        await member.remove_roles(mute_role)
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} {member.mention} has been unmuted."))
        view.add_item(container)
        await ctx.send(view=view)



# ===========================================================================
# TEMPMUTE
# ===========================================================================

@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def tempmute(ctx, member: discord.Member, duration: int, *, reason="No reason provided"):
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


# ===========================================================================
# MODLOG
# ===========================================================================

@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def modlog(ctx, member: discord.Member):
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


# ===========================================================================
# PURGE
# ===========================================================================


@bot.command()
@has_role(CONFIG["MOD_ROLE_ID"])
async def purge(ctx, *args):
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

# ===========================================================================
# KICK
# ===========================================================================


@bot.command()
@has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
async def kick(ctx, member: discord.Member, *, reason="No reason provided"):
    await member.kick(reason=reason)
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} Kicked {member.mention}.\nReason: {reason}"))
    view.add_item(container)
    await ctx.send(view=view)

    try:
        await dm_user(member, "You were kicked", f"You were kicked from `{ctx.guild.name}`.\nReason: {reason}")
    except: pass


# ===========================================================================
# CHANNEL LOCK
# ===========================================================================


@bot.command()
@has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
async def lock(ctx, channel: discord.TextChannel = None):
    channel = channel or ctx.channel
    role = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
    await channel.set_permissions(role, send_messages=False)
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Locked {channel.mention}. Members cannot send messages."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# CHANNEL UNLOCK
# ===========================================================================


@bot.command()
@has_role(CONFIG["SENIOR_MOD_ROLE_ID"])
async def unlock(ctx, channel: discord.TextChannel = None):
    channel = channel or ctx.channel
    role = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
    await channel.set_permissions(role, send_messages=True)
    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Unlocked {channel.mention}. Members can send messages again."))
    view.add_item(container)
    await ctx.send(view=view)


# ===========================================================================
# WHOIS
# ===========================================================================

@bot.command(name="whois")
async def whois(ctx, member: discord.Member = None):
    member = member or ctx.author

    def format_discord_timestamp(dt):
        return f"<t:{int(dt.timestamp())}:F>"


    roles = [role.mention for role in member.roles if role != ctx.guild.default_role]
    roles_display = "\n".join(roles) if roles else "None"


    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.Section(
            discord.ui.TextDisplay(
                f"## Whois {member.display_name}\n"
                f"**Nickname:** `{member.nick if member.nick else 'None'}`\n"
                f"**Mention:** {member.mention}\n"
                f"**Username:** `{member.name}`\n"
                f"**User ID:** `{member.id}`\n\n"
                f"**Account Created:** {format_discord_timestamp(member.created_at)}\n"
                f"**Joined Server:** {format_discord_timestamp(member.joined_at)}"
            ),
            accessory=discord.ui.Thumbnail(media=member.display_avatar.url)
        )
    )

    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            f"**Roles:**\n{roles_display}"
        )
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(f"-# Requested by {ctx.author}")
    )
    view.add_item(container)
    reply = await ctx.reply(view=view, mention_author=False)
    await asyncio.sleep(60)
    try:
        await ctx.message.delete()
    except: pass
    try:
        await reply.delete()
    except: pass



# ===========================================================================
# CALC
# ===========================================================================

import requests

@bot.command(name="calc")
async def calc(ctx, *, equation):
    await ctx.message.delete(delay=0)

    expression = equation.replace("x", "*").replace(",", ".")
    api_url = "https://api.mathjs.org/v4/"

    try:
        response = requests.get(api_url, params={"expr": expression})
        if response.status_code == 200:
            result = response.text
        else:
            raise Exception("Math API error")

        embed = discord.Embed(
            title=F"{CONFIG['EMOJIS']['staff']} Calculation Result",
            description=f"### {CONFIG['EMOJIS']['arrow']}**Expression**\n`{equation}`\n### {CONFIG['EMOJIS']['arrow']}**Result**\n`{result}`",
            color=discord.Color.green(),
            timestamp=ctx.message.created_at
        )

    except Exception:
        embed = discord.Embed(
            title=f"{CONFIG['EMOJIS']['error']} Calculation Failed",
            description=f"### **Expression**\n`{equation}`\n\n### **Error**\n`Invalid or unsupported expression.`",
            color=discord.Color.red(),
            timestamp=ctx.message.created_at
        )

    embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1302239644670234655/0c00ee10-e171-49f1-8f13-6ae39fe761d3.png")
    embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
    embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)

    reply = await ctx.send(embed=embed)
    await asyncio.sleep(60)
    try:
        await reply.delete()
    except:
        pass



# ===========================================================================
# CONVERT
# ===========================================================================

@bot.command(aliases=['exch'])
async def convert(ctx, amount: float, from_currency: str, to_currency: str):
    await ctx.message.delete()

    from_currency = from_currency.lower()
    to_currency = to_currency.lower()

    supported_pairs = {
        "eur": ["usd", "ltc", "inr"],
        "usd": ["eur", "ltc", "inr", "gbp"],
        "inr": ["usd", "ltc"],
        "gbp": ["usd", "ltc"],
        "ltc": ["usd", "eur", "gbp", "inr"]
    }

    if from_currency not in supported_pairs or to_currency not in supported_pairs[from_currency]:
        error_embed = discord.Embed(
            title=f"{CONFIG['EMOJIS']['error']} Conversion Failed",
            description="Unsupported currency pair. Only specific pairs are available.",
            color=discord.Color.red()
        )
        msg = await ctx.send(embed=error_embed)
        await asyncio.sleep(10)
        return await msg.delete()

    # determine coin ID for CoinGecko
    coin_map = {
        "usd": "usd",
        "eur": "eur",
        "gbp": "gbp",
        "inr": "inr",
        "ltc": "litecoin"
    }

    try:
        # get price
        if from_currency == "ltc":
            response = requests.get(f"https://api.coingecko.com/api/v3/simple/price",
                                    params={"ids": "litecoin", "vs_currencies": to_currency})
            rate = response.json()["litecoin"][to_currency]
            converted = amount * rate
        elif to_currency == "ltc":
            response = requests.get(f"https://api.coingecko.com/api/v3/simple/price",
                                    params={"ids": "litecoin", "vs_currencies": from_currency})
            rate = response.json()["litecoin"][from_currency]
            converted = amount / rate
        else:
            # use USD or EUR as a pivot currency
            response = requests.get(f"https://api.coingecko.com/api/v3/exchange_rates")
            rates = response.json()["rates"]

            if from_currency not in rates or to_currency not in rates:
                raise ValueError("Invalid currency codes.")

            rate = rates[to_currency]["value"] / rates[from_currency]["value"]
            converted = amount * rate

        embed = discord.Embed(
            title=f"{CONFIG['EMOJIS']['refresh']} Currency Conversion",
            description=(
                f"**{amount:.2f} {from_currency.upper()} ➔ {converted:.2f} {to_currency.upper()}**\n\n"
                f"__**{CONFIG['EMOJIS']['arrow']} Amount**__\n\n`{amount} {from_currency.upper()}`\n\n"
                f"__**{CONFIG['EMOJIS']['arrow']} Converted To**__\n\n`{converted:.2f} {to_currency.upper()}`\n\n"
                f"**Exchange Rate**\n\n`1 {from_currency.upper()} = {rate:.4f} {to_currency.upper()}`"
            ),
            color=discord.Color.green()
        )
        embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1302230820164993115/09a5e360-5f2a-4dd3-b34a-a4a91d74c712.png")
        embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
        embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)

        reply = await ctx.send(embed=embed)
        await asyncio.sleep(60)
        await reply.delete()

    except Exception as e:
        print(f"[Conversion Error] {e}")
        fail = discord.Embed(
            title=f"{CONFIG['EMOJIS']['error']} Conversion Failed",
            description="Failed to fetch conversion rate or invalid values.",
            color=discord.Color.red()
        )
        msg = await ctx.send(embed=fail)
        await asyncio.sleep(10)
        await msg.delete()
        

# ===========================================================================
# TRANSCRIPT
# ===========================================================================

os.makedirs("transcripts/screenshots", exist_ok=True)

# Jinja2 HTML template
html_template = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Transcript</title>
  <style>
    body { background-color: #2f3136; font-family: 'Segoe UI'; color: #dcddde; margin: 0; padding: 20px; }
    .container { max-width: 1000px; margin-left: 20px; }
    .message { display: flex; align-items: flex-start; margin-bottom: 16px; padding: 8px 0; }
    .avatar { width: 32px; height: 32px; border-radius: 50%; margin-right: 12px; }
    .content { background-color: #36393f; padding: 10px 14px; border-radius: 8px; max-width: 100%; }
    .username { font-weight: bold; color: white; }
    .timestamp { color: #72767d; font-size: 12px; margin-left: 8px; }
    .text { margin-top: 4px; white-space: pre-wrap; }
    .attachment img { margin-top: 8px; max-width: 300px; border-radius: 4px; }
    .footer { margin-top: 32px; color: #aaa; font-size: 12px; text-align: center; }
  </style>
</head>
<body>
  <div class="container">
    {% for msg in messages %}
    <div class="message">
      <img class="avatar" src="{{ msg.avatar }}" />
      <div class="content">
        <div><span class="username">{{ msg.author }}</span><span class="timestamp">{{ msg.time }}</span></div>
        <div class="text">{{ msg.content|safe }}</div>
        {% if msg.attachment %}
        <div class="attachment"><img src="screenshots/{{ msg.attachment }}" /></div>
        {% endif %}
      </div>
    </div>
    {% endfor %}
    <div class="footer">Generated on {{ date }}</div>
  </div>
</body>
</html>
"""

def linkify(text):
    url_pattern = r"(https?://[^\s]+)"
    text = re.sub(url_pattern, r'<a href="\1" target="_blank">\1</a>', text)
    return text

@bot.command()
async def transcript(ctx, user: discord.Member = None, limit: int = 300):
    await ctx.message.delete()
    messages = []

    async for msg in ctx.channel.history(limit=limit, oldest_first=True):
        attachment_filename = None
        if msg.attachments:
            attachment = msg.attachments[0]
            attachment_filename = f"{msg.id}_{attachment.filename}"
            path = f"transcripts/screenshots/{attachment_filename}"
            async with aiohttp.ClientSession() as session:
                async with session.get(attachment.url) as resp:
                    if resp.status == 200:
                        with open(path, 'wb') as f:
                            f.write(await resp.read())

        content = linkify(discord.utils.escape_mentions(msg.clean_content))
        messages.append({
            "author": str(msg.author),
            "time": msg.created_at.strftime("%d %b %Y • %H:%M"),
            "content": content,
            "attachment": attachment_filename,
            "avatar": msg.author.display_avatar.url
        })

    # Timestamp and filename with channel name
    now = datetime.datetime.now()
    formatted_date = now.strftime("%Y-%m-%d")
    file_name = f"transcript-{ctx.channel.name}-{formatted_date}.html"
    file_path = f"transcripts/{file_name}"

    rendered = Template(html_template).render(
        messages=messages,
        date=now.strftime("%A, %d %B %Y • %H:%M")
    )

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(rendered)

    file = discord.File(file_path, filename=file_name)
    transcript_channel = bot.get_channel(CONFIG["TRANSCRIPT_CHANNEL_ID"])

    # Log embed to TRANSCRIPT_CHANNEL_ID
    log_embed = discord.Embed(
        title="📄 Transcript Saved",
        description=f"Transcript from {ctx.channel.mention}",
        color=discord.Color.blurple(),
        timestamp=now
    )
    log_embed.add_field(name="Requested By", value=ctx.author.mention, inline=True)
    log_embed.add_field(name="Channel Name", value=f"`{ctx.channel.name}`", inline=True)
    log_embed.add_field(name="Messages Logged", value=str(len(messages)), inline=True)
    log_embed.set_footer(text=f"{formatted_date} • {ctx.guild.name}", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)

    await transcript_channel.send(embed=log_embed, file=file)

    # DM to target user if provided
    if user:
        try:
            embed = discord.Embed(
                title="📄 Your Transcript",
                description=f"Here’s the transcript from **{ctx.guild.name}** · {ctx.channel.mention}.",
                color=discord.Color.green(),
                timestamp=now
            )
            embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)
            await user.send(embed=embed, file=discord.File(file_path, filename=file_name))
        except discord.Forbidden:
            await ctx.send(f"{CONFIG['EMOJIS']['error']} Couldn't DM {user.mention}. They might have DMs turned off.", delete_after=10)


# ===========================================================================
# BALANCE
# ===========================================================================

@bot.command()
async def bal(ctx, ltc_address: str = None):
    # Get address from reply if not provided
    if not ltc_address and ctx.message.reference:
        try:
            replied_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
            if replied_msg:
                ltc_address = replied_msg.content.strip()
        except:
            pass

    if not ltc_address:
        warn = discord.Embed(
            title=f"{CONFIG['EMOJIS']['warning']} Address Missing",
            description="Please provide a valid **Litecoin address** or reply to a message containing it.",
            color=discord.Color.orange()
        )
        msg = await ctx.send(embed=warn)
        await asyncio.sleep(8)
        return await msg.delete()

    try:
        res = requests.get(f"https://api.blockcypher.com/v1/ltc/main/addrs/{ltc_address}/balance")
        res.raise_for_status()
        data = res.json()
        confirmed = data["balance"] / 10**8
        unconfirmed = data["unconfirmed_balance"] / 10**8
        total_received = data["total_received"] / 10**8
        total_sent = data["total_sent"] / 10**8
    except Exception:
        err = discord.Embed(
            title=f"{CONFIG['EMOJIS']['cancel/cross']} Failed to fetch balance",
            description="Could not fetch data from BlockCypher. Please try again.",
            color=discord.Color.red()
        )
        msg = await ctx.send(embed=err)
        await asyncio.sleep(10)
        return await msg.delete()

    try:
        cg = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd")
        usd_price = cg.json()["litecoin"]["usd"]
    except Exception:
        usd_price = 0

    confirmed_usd = confirmed * usd_price
    unconfirmed_usd = unconfirmed * usd_price
    received_usd = total_received * usd_price
    sent_usd = total_sent * usd_price

    embed = discord.Embed(
        title=f"{CONFIG['EMOJIS']['ltc_emoji']} Litecoin Address Balance",
        description=f"Here are the details for address\n`{ltc_address}`:",
        color=discord.Color.green()
    )
    embed.add_field(name="Confirmed Balance (LTC):", value=f"• `{confirmed:.8f} LTC`", inline=False)
    embed.add_field(name="Confirmed Balance (USD):", value=f"• `${confirmed_usd:,.2f} USD`", inline=False)
    embed.add_field(name="Unconfirmed Balance (LTC):", value=f"• `{unconfirmed:.8f} LTC`", inline=False)
    embed.add_field(name="Unconfirmed Balance (USD):", value=f"• `${unconfirmed_usd:,.2f} USD`", inline=False)
    embed.add_field(name="Total Received (USD):", value=f"• `${received_usd:,.2f} USD`", inline=False)
    embed.add_field(name="Total Sent (USD):", value=f"• `${sent_usd:,.2f} USD`", inline=False)
    embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1307709183948488765/3f6e1af5-ec64-4105-8889-c86290a6a1d1.png")
    embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
    embed.set_footer(text=f"Requested by {ctx.author} | Data from BlockCypher", icon_url=ctx.author.display_avatar.url)

    # Send the reply BEFORE deleting ctx.message
    reply = await ctx.reply(embed=embed, mention_author=False)

    # Wait before cleanup
    await asyncio.sleep(60)

    try:
        await reply.delete()
    except discord.NotFound:
        pass

    try:
        await ctx.message.delete()
    except discord.NotFound:
        pass

# ===========================================================================
# TX
# ===========================================================================

@bot.command(aliases=["txinfo", "transaction"])
async def tx(ctx, txid: str = None):
    await ctx.message.delete()

    if not txid and ctx.message.reference:
        try:
            replied_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
            if replied_msg:
                txid = replied_msg.content.strip()
        except:
            pass

    if not txid:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {CONFIG['EMOJIS']['warning']} Transaction ID Missing"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
                discord.ui.TextDisplay(
                    "Please provide a valid **LTC Transaction ID** or reply to a message containing it."
                )
            )
        
        view.add_item(container)
        msg = await ctx.send(view=view)
        await asyncio.sleep(8)
        return await msg.delete()

    try:
        # Get transaction data
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://api.blockcypher.com/v1/ltc/main/txs/{txid}") as response:
                if response.status != 200:
                    raise Exception("BlockCypher failed")
                data = await response.json()

        # Get LTC → USD rate
        cg = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd")
        usd_price = cg.json()["litecoin"]["usd"]

        total_value = data['total'] / 1e8
        usd_total = total_value * usd_price

        sent_time = data['received']
        dt_obj = datetime.datetime.fromisoformat(sent_time.replace("Z", "+00:00"))
        rel_ts = f"<t:{int(dt_obj.timestamp())}:R>"

        confirmations = data.get("confirmations", 0)
        inputs = data.get("inputs", [])
        outputs = data.get("outputs", [])

        # Format inputs
        input_text = ""
        for i in inputs:
            addr = i['addresses'][0] if i['addresses'] else "`Unknown`"
            value_ltc = i.get('output_value', 0) / 1e8
            value_usd = value_ltc * usd_price
            input_text += f"- **[{addr}](https://live.blockcypher.com/ltc/address/{addr})**\n" \
                          f"> **{value_ltc:.8f} LTC | ${value_usd:,.2f} USD**" 
        if not input_text:
            input_text = "No input data available."

        # Format outputs
        output_text = ""
        for o in outputs:
            addr = o['addresses'][0] if o['addresses'] else "`Unknown`"
            value_ltc = o['value'] / 1e8
            value_usd = value_ltc * usd_price
            output_text += f"- **[{addr}](https://live.blockcypher.com/ltc/address/{addr})**\n" \
                           f"> **{value_ltc:.8f} LTC | ${value_usd:,.2f} USD**"
        if not output_text:
            output_text = "No output data available."

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {CONFIG['EMOJIS']['ltc_emoji']} Litecoin Transaction Details\n"
                "**Here's a detailed overview of the transaction you requested:**"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**Total Output Amount**\n"
                f"`{total_value:.8f} LTC` | `${usd_total:,.2f}`"
            )
        )
        container.add_item(
            discord.ui.TextDisplay(
                f"**Sent at:** {rel_ts}\n"
                f"**Confirmations:** **`{confirmations}/6`**"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**Inputs ({len(inputs)})**\n{input_text}"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**Outputs ({len(outputs)})**\n{output_text}"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"-# Requested by {ctx.author}"
            )
        )
        view.add_item(container)
        reply = await ctx.send(view=view, delete_after=60)

    except Exception:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {CONFIG['EMOJIS']['cancel/cross']} Failed to fetch transaction data\n"
                "Check the TXID or try again later."
            )
        )
        view.add_item(container)
        try:
            reply = await ctx.reply(view=view, mention_author=False)
        except discord.HTTPException:
            reply = await ctx.send(view=view)

        try:
            await ctx.message.delete()
        except discord.NotFound:
            pass



# ===========================================================================
# CUSTOM
# ===========================================================================

# @bot.command()
# async def custom(ctx):
#    slots = load_json(SLOTS_FILE)
#    uid = str(ctx.author.id)
#
#    if uid not in slots:
#        view = discord.ui.LayoutView()
#        container = discord.ui.Container(accent_color=None)
#        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['error']} You don't own a slot."))
#        view.add_item(container)
#        return await ctx.send(view=view)
#
#    slot = slots[uid]
#    slot_channel = bot.get_channel(slot["channel_id"])
#
#    embed = discord.Embed(
#        title="Slot Customization",
#        description="Click the button below to set a custom emoji prefix for your slot.",
#        color=discord.Color.green()
#    )
#
#    view = CustomEmojiView(ctx.author, slot_channel)
#    
#    # Send and auto-delete after 2 minutes
#    sent_msg = await ctx.reply(embed=embed, view=view, mention_author=False, delete_after=120)



# ===========================================================================
#   BOTINFO
# ===========================================================================

@bot.command(name="botinfo")
async def botinfo(ctx):
    current_time = datetime.datetime.utcnow()
    uptime = str(current_time - bot_start_time).split('.')[0]

    python_version = platform.python_version()
    dpy_version = discord.__version__

    guild_count = len(bot.guilds)
    user_count = len(set(bot.get_all_members()))
    latency = round(bot.latency * 1000)

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(
        discord.ui.TextDisplay("## Bot Information")
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay(
            f"**⏱ Uptime**\n`{uptime}`\n\n"
            f"**📡 Latency**\n`{latency}ms`\n\n"
            f"**🌐 Servers**\n`{guild_count}`"
        )
    )
    container.add_item(discord.ui.Separator())
    container.add_item(
        discord.ui.TextDisplay("-# Made by joystoss | 1493505373611753562")
    )
    view.add_item(container)
    bot_message = await ctx.send(view=view, delete_after=120)
    try:
        await ctx.message.delete(delay=120)
    except:
        pass



# ===========================================================================
# DELETE SLOT
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def deleteslot(ctx, user: discord.Member):
    slots = load_json(SLOTS_FILE)
    uid = str(user.id)

    if uid not in slots:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} {user.mention} does not have an active slot."))
        view.add_item(container)
        return await ctx.send(view=view)

    slot = slots[uid]
    channel = bot.get_channel(slot["channel_id"])

    # Delete the slot channel if it exists
    if channel:
        try:
            await channel.delete(reason=f"Slot deleted by {ctx.author}")
        except Exception as e:
            print(f"[DeleteSlot Channel Error]: {e}")

    # Remove roles
    try:
        if slot["plan"] == "standard":
            role = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
            if role and role in user.roles:
                await user.remove_roles(role)
        elif slot["plan"] == "elite":
            role = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
            if role and role in user.roles:
                await user.remove_roles(role)
        access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role and access_role in user.roles:
            await user.remove_roles(access_role)
    except Exception as e:
        print(f"[DeleteSlot Role Error]: {e}")

    # Remove from JSON
    slots.pop(uid)
    save_json(SLOTS_FILE, slots)

    # DM the user
    await dm_user(user, f"{CONFIG['EMOJIS']['cancel/cross']} Slot Deleted",
                  f"Your slot has been permanently deleted by staff.")

    # Log it
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['cancel/cross']} Slot Deleted",
            f"Slot for {user.mention} permanently deleted by {ctx.author.mention}."
        ))

    view = discord.ui.LayoutView()
    container = discord.ui.Container(accent_color=None)
    container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot for {user.mention} has been deleted and removed from records."))
    view.add_item(container)
    await ctx.send(view=view)




# ===========================================================================
# DM / DMALL
# ===========================================================================

@bot.command(name="dm")
@commands.has_permissions(administrator=True)
async def dm_command(ctx, user: discord.Member, *, message: str):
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


@bot.command(name="dmall")
@commands.has_permissions(administrator=True)
async def dmall(ctx, *, message: str):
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
    log_chan = bot.get_channel(ADMIN_LOG_CHANNEL)
    if log_chan:
        await log_chan.send(view=timestamp_embed(
            "📢 DM Broadcast Sent",
            f"By {ctx.author.mention}\nSent: {success} | Failed: {failed}\nMessage: {message[:200]}"
        ))



# ===========================================================================
# SAY
# ===========================================================================

@bot.command()
@commands.has_permissions(administrator=True)
async def say(ctx, *, message: str):
    try:
        await ctx.message.delete()
    except:
        pass
    await ctx.send(message)

    
# ===========================================================================
# ERROR HANDLING FOR COMMANDS
# ===========================================================================



@create.error
@revoke.error
@restore.error
@hold.error
@unhold.error
async def admin_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} You don't have permission to use this command."))
        view.add_item(container)
        await ctx.send(view=view)
    elif isinstance(error, commands.BadArgument):
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid argument. Please check your input."))
        view.add_item(container)
        await ctx.send(view=view)

    else:
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} An error occurred: {error}"))
        view.add_item(container)
        await ctx.send(view=view)

        
# ===========================================================================
# RUN THE BOT
# ===========================================================================

bot.run(CONFIG["YOUR_BOT_TOKEN"])


