import discord
from discord.ext import commands
from discord import app_commands
import json
import os
from typing import Optional

# ---------- Persistent config file ----------
CONFIG_FILE = "config.json"

def load_config():
    """Load trigger word and role ID from json file"""
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            return json.load(f)
    return {"trigger_word": "/Asclade", "role_id": None}

def save_config(data):
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=4)

# ---------- Bot setup ----------
intents = discord.Intents.default()
intents.presences = True      # Needed to read custom status
intents.members = True        # Needed to manage roles
intents.message_content = False  # Not required

class PicPermsBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)
        self.config = load_config()
        self.trigger_word = self.config.get("trigger_word", "/Asclade")
        self.role_id = self.config.get("role_id")

    async def setup_hook(self):
        await self.tree.sync()
        print(f"✅ Synced slash commands")

bot = PicPermsBot()

# ---------- Helper function: update a single member ----------
async def update_member_perms(member: discord.Member):
    """Give role if trigger word is in custom status, otherwise remove it."""
    if bot.role_id is None:
        return  # role not configured yet

    role = member.guild.get_role(bot.role_id)
    if role is None:
        print(f"⚠️ Role ID {bot.role_id} not found in guild {member.guild.name}")
        return

    # Look for a custom status activity
    has_trigger = False
    for activity in member.activities:
        if activity.type == discord.ActivityType.custom:
            # Custom status text is stored in activity.state
            status_text = getattr(activity, "state", "") or ""
            if bot.trigger_word.lower() in status_text.lower():
                has_trigger = True
                break

    # Apply role changes
    if has_trigger and role not in member.roles:
        await member.add_roles(role, reason=f"Trigger word '{bot.trigger_word}' found in status")
        print(f"✅ {member} gained {role.name}")
    elif not has_trigger and role in member.roles:
        await member.remove_roles(role, reason=f"Trigger word removed from status")
        print(f"❌ {member} lost {role.name}")

# ---------- Events ----------
@bot.event
async def on_ready():
    print(f"🤖 Logged in as {bot.user}")
    # Sync all members on startup (only if role is configured)
    if bot.role_id:
        for guild in bot.guilds:
            print(f"Scanning {guild.name}...")
            for member in guild.members:
                # Avoid hitting rate limits, but it's fine for a one‑time scan
                await update_member_perms(member)
    else:
        print("⚠️ No role configured yet. Use /set-role first.")

@bot.event
async def on_presence_update(before: discord.Member, after: discord.Member):
    """Called when a member changes their status (including custom status)."""
    # Only act if the custom status text actually changed
    before_text = ""
    after_text = ""
    for a in before.activities:
        if a.type == discord.ActivityType.custom:
            before_text = getattr(a, "state", "") or ""
            break
    for a in after.activities:
        if a.type == discord.ActivityType.custom:
            after_text = getattr(a, "state", "") or ""
            break

    if before_text != after_text:
        await update_member_perms(after)

# ---------- Slash commands ----------
@bot.tree.command(name="set-trigger", description="Set the secret word required in custom status")
@app_commands.default_permissions(administrator=True)
async def set_trigger(interaction: discord.Interaction, word: str):
    """Admin only: change the trigger word."""
    bot.trigger_word = word
    bot.config["trigger_word"] = word
    save_config(bot.config)
    await interaction.response.send_message(f"✅ Trigger word set to: `{word}`", ephemeral=True)

@bot.tree.command(name="set-role", description="Set which role gives picture permissions")
@app_commands.default_permissions(administrator=True)
async def set_role(interaction: discord.Interaction, role: discord.Role):
    """Admin only: choose the role to assign."""
    bot.role_id = role.id
    bot.config["role_id"] = role.id
    save_config(bot.config)
    await interaction.response.send_message(f"✅ Picture permission role set to: {role.mention}", ephemeral=True)

@bot.tree.command(name="scan", description="Force a full scan of all members (fixes any mismatches)")
@app_commands.default_permissions(administrator=True)
async def scan_all(interaction: discord.Interaction):
    """Re‑check every member in the server."""
    await interaction.response.defer(ephemeral=True)
    if bot.role_id is None:
        await interaction.followup.send("⚠️ No role configured yet. Use `/set-role` first.", ephemeral=True)
        return

    count = 0
    for member in interaction.guild.members:
        await update_member_perms(member)
        count += 1
    await interaction.followup.send(f"✅ Scanned {count} members.", ephemeral=True)

@bot.tree.command(name="check", description="Check a specific user's status and current permissions")
async def check_user(interaction: discord.Interaction, user: discord.Member):
    """Show if the user has the trigger word in their status and if they have the role."""
    if bot.role_id is None:
        await interaction.response.send_message("⚠️ No picture role configured yet.", ephemeral=True)
        return

    role = interaction.guild.get_role(bot.role_id)
    has_role = role in user.roles if role else False

    # Find custom status text
    status_text = ""
    for activity in user.activities:
        if activity.type == discord.ActivityType.custom:
            status_text = getattr(activity, "state", "") or ""
            break

    has_trigger = bot.trigger_word.lower() in status_text.lower()

    embed = discord.Embed(title=f"Status for {user.display_name}", color=discord.Color.blue())
    embed.add_field(name="Custom status", value=f"`{status_text or '—none—'}`", inline=False)
    embed.add_field(name=f"Contains `{bot.trigger_word}`", value="✅ Yes" if has_trigger else "❌ No", inline=True)
    embed.add_field(name="Has picture role", value="✅ Yes" if has_role else "❌ No", inline=True)

    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="remove-role", description="Remove the picture role from a user manually")
@app_commands.default_permissions(administrator=True)
async def remove_role_manual(interaction: discord.Interaction, user: discord.Member):
    """Admin only: forcefully remove the picture role."""
    if bot.role_id is None:
        await interaction.response.send_message("⚠️ No role configured.", ephemeral=True)
        return
    role = interaction.guild.get_role(bot.role_id)
    if role and role in user.roles:
        await user.remove_roles(role, reason="Manual removal by admin")
        await interaction.response.send_message(f"✅ Removed {role.name} from {user.mention}", ephemeral=True)
    else:
        await interaction.response.send_message(f"ℹ️ {user.mention} does not have the picture role.", ephemeral=True)

# ---------- Run the bot ----------
if __name__ == "__main__":
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        print("❌ Please set the DISCORD_TOKEN environment variable.")
    else:
        bot.run(token)
      
