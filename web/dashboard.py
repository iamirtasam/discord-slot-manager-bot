"""Flask web dashboard. The bot object is injected via start_dashboard()."""

import os
import datetime
import threading

from flask import Flask, render_template, jsonify
from flask_cors import CORS

from core.config import CONFIG, PING_LIMITS, CATEGORIES, bot_start_time
from core.storage import SLOTS_FILE, REVOKED_FILE, load_json

app = Flask(__name__)
CORS(app)

# Set by start_dashboard() once the bot is ready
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


def start_dashboard(bot):
    """Store the bot reference and launch Flask in a daemon thread."""
    global bot_instance
    bot_instance = bot
    thread = threading.Thread(target=run_flask, daemon=True)
    thread.start()
