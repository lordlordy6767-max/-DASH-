import discord
from discord.ext import commands
from discord import app_commands
import json, os, random, asyncio, datetime
from threading import Thread
from http.server import HTTPServer, BaseHTTPRequestHandler

TOKEN = os.environ.get("TOKEN", "YOUR_BOT_TOKEN_HERE")

# --- RENDER PORT FIX - keeps Render alive ---
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"DASH is online!")
    def log_message(self, *args): pass

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    print(f"Web server running on port {port}")

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)

if not os.path.exists("data.json"):
    json.dump({"invites": {}, "leavers": {}, "members": {}, "count": {}, "last_counter": {}, "bombs": {}, "tickets": {}, "staff_ratings": {}, "config": {}}, open("data.json","w"))
def load(): return json.load(open("data.json"))
def save(d): json.dump(d, open("data.json","w"), indent=2)

def get_color_roles(guild):
    d = load()
    cfg = d.get("config", {}).get(str(guild.id), {})
    out = []
    for slot, rid in cfg.get("color_roles", {}).items():
        r = guild.get_role(rid)
        if r: out.append((slot, r))
    return out

def get_color_role_ids(guild_id):
    d = load()
    cfg = d.get("config", {}).get(str(guild_id), {})
    return list(cfg.get("color_roles", {}).values())

def get_staff_role(guild):
    d = load()
    cfg = d.get("config", {}).get(str(guild.id), {})
    rid = cfg.get("staff_role")
    return guild.get_role(rid) if rid else None

def get_ticket_categories(guild_id):
    d = load()
    cfg = d.get("config", {}).get(str(guild_id), {})
    cats = cfg.get("ticket_categories", {})
    if not cats:
        return [{"name": "Support", "emoji": "🆘"}, {"name": "Report", "emoji": "🚨"}, {"name": "Partnership", "emoji": "🤝"}, {"name": "Suggestion", "emoji": "💡"}]
    return [cats[k] for k in sorted(cats, key=lambda x: int(x))]

@bot.event
async def on_ready():
    print(f"DASH online as {bot.user}")
    # Keep buttons alive after restart
    for g in bot.guilds:
        try:
            bot.add_view(ColorView(g))
            bot.add_view(TicketOpenView(str(g.id)))
        except: pass
    try: await bot.tree.sync()
    except Exception as e: print(e)
    d = load()
    for g in bot.guilds:
        try:
            invites = await g.invites()
            d["invites"][str(g.id)] = {i.code: i.uses for i in invites}
        except: pass
    save(d)

@bot.event
async def on_member_join(member):
    d = load(); gid = str(member.guild.id)
    inviter_id = None; used_code = None
    try:
        new_invites = await member.guild.invites()
        old = d.get("invites", {}).get(gid, {})
        for inv in new_invites:
            if inv.uses > old.get(inv.code, 0):
                used_code = inv.code
                inviter_id = inv.inviter.id if inv.inviter else None
                break
        d["invites"][gid] = {i.code: i.uses for i in new_invites}
    except: pass
    d.setdefault("members", {}).setdefault(gid, {})[str(member.id)] = {"inviter": inviter_id, "code": used_code, "joined_at": datetime.datetime.now().isoformat()}
    save(d)

@bot.event
async def on_member_remove(member):
    d = load(); gid = str(member.guild.id)
    info = d.get("members", {}).get(gid, {}).get(str(member.id), {})
    inviter_id = info.get("inviter")
    inviter = f"<@{inviter_id}>" if inviter_id else "Unknown / Direct Link"
    days = "Unknown"
    if info.get("joined_at"):
        try:
            delta = datetime.datetime.now() - datetime.datetime.fromisoformat(info["joined_at"])
            days = f"{delta.days} days"
        except: pass
    entry = {"name": str(member), "id": member.id, "inviter": inviter_id, "inviter_mention": inviter, "left_at": datetime.datetime.now().isoformat(), "days": days}
    d.setdefault("leavers", {}).setdefault(gid, []).insert(0, entry)
    d["leavers"][gid] = d["leavers"][gid][:50]
    save(d)
    cfg = d.get("config", {}).get(gid, {})
    if cfg.get("left_log"):
        ch = member.guild.get_channel(cfg["left_log"])
        if ch:
            e = discord.Embed(title="👋 Member Left", color=0xFF5555)
            e.add_field(name="Who", value=f"{member.mention} ({member})", inline=False)
            e.add_field(name="Invited By", value=inviter, inline=True)
            e.add_field(name="Was here for", value=days, inline=True)
            await ch.send(embed=e)

@bot.tree.command(name="left", description="See who left and who invited them")
@app_commands.describe(user="Check one person (optional)")
async def left_cmd(interaction: discord.Interaction, user: discord.User = None):
    d = load(); gid = str(interaction.guild.id)
    leavers = d.get("leavers", {}).get(gid, [])
    if user:
        found = next((x for x in leavers if x["id"] == user.id), None)
        if not found:
            return await interaction.response.send_message(f"No record for {user.mention} - they left before DASH was added or haven't left.", ephemeral=True)
        e = discord.Embed(title=f"📤 {found['name']} left", color=0xFF5555)
        e.add_field(name="Invited By", value=found["inviter_mention"])
        e.add_field(name="Was here for", value=found["days"])
        return await interaction.response.send_message(embed=e)
    e = discord.Embed(title="📤 Last 10 People Who Left", color=0x111111)
    desc = ""
    for x in leavers[:10]:
        desc += f"• **{x['name']}** - invited by {x['inviter_mention']} - {x['days']}\n"
    e.description = desc or "No one left yet."
    await interaction.response.send_message(embed=e)

@bot.tree.command(name="set-color-role", description="Link an EXISTING role you created to a color slot")
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(slot="Slot 1-7", role="Role YOU created in Server Settings", emoji="Emoji for this role, e.g. 🔴")
async def set_color_role(interaction: discord.Interaction, slot: int, role: discord.Role, emoji: str = "🎨"):
    if slot < 1 or slot > 7:
        return await interaction.response.send_message("Slot must be 1-7", ephemeral=True)
    d = load(); cfg = d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})
    cfg.setdefault("color_roles", {})[str(slot)] = role.id
    cfg.setdefault("color_emojis", {})[str(slot)] = emoji
    save(d)
    await interaction.response.send_message(f"✅ Slot {slot} = {role.mention} {emoji}", ephemeral=True)

@bot.tree.command(name="remove-color-role", description="Unlink a color slot")
@app_commands.checks.has_permissions(administrator=True)
async def remove_color_role(interaction: discord.Interaction, slot: int):
    d = load(); cfg = d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})
    cfg.get("color_roles", {}).pop(str(slot), None)
    cfg.get("color_emojis", {}).pop(str(slot), None)
    save(d)
    await interaction.response.send_message(f"✅ Slot {slot} removed.", ephemeral=True)

@bot.tree.command(name="set-staff-role", description="Set which EXISTING role is staff for tickets")
@app_commands.checks.has_permissions(administrator=True)
async def set_staff_role(interaction: discord.Interaction, role: discord.Role):
    d = load(); cfg = d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})
    cfg["staff_role"] = role.id; save(d)
    await interaction.response.send_message(f"✅ Staff role set to {role.mention}", ephemeral=True)

@bot.tree.command(name="set-ticket-category", description="Add a ticket category YOU choose")
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(slot="Slot 1-6", name="Category name YOU want", emoji="Emoji for it")
async def set_ticket_category(interaction: discord.Interaction, slot: int, name: str, emoji: str = "🎫"):
    if slot < 1 or slot > 6:
        return await interaction.response.send_message("Slot must be 1-6", ephemeral=True)
    d = load(); cfg = d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})
    cfg.setdefault("ticket_categories", {})[str(slot)] = {"name": name, "emoji": emoji}
    save(d)
    await interaction.response.send_message(f"✅ Ticket category {slot} = {emoji} {name}", ephemeral=True)

@bot.tree.command(name="remove-ticket-category", description="Remove a ticket category")
@app_commands.checks.has_permissions(administrator=True)
async def remove_ticket_category(interaction: discord.Interaction, slot: int):
    d = load(); cfg = d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})
    cfg.get("ticket_categories", {}).pop(str(slot), None)
    save(d)
    await interaction.response.send_message(f"✅ Category {slot} removed.", ephemeral=True)

@bot.tree.command(name="setup-info", description="See what roles/channels/categories DASH is using")
@app_commands.checks.has_permissions(administrator=True)
async def setup_info(interaction: discord.Interaction):
    d = load(); cfg = d.get("config", {}).get(str(interaction.guild.id), {})
    desc = ""
    for slot, rid in cfg.get("color_roles", {}).items():
        r = interaction.guild.get_role(rid)
        em = cfg.get("color_emojis", {}).get(slot, "🎨")
        desc += f"{em} Color Slot {slot}: {r.mention if r else 'Deleted role'}\n"
    for slot, c in cfg.get("ticket_categories", {}).items():
        desc += f"{c['emoji']} Ticket {slot}: {c['name']}\n"
    staff = get_staff_role(interaction.guild)
    desc += f"\nStaff: {staff.mention if staff else 'Not set - /set-staff-role'}\n"
    desc += f"Counting: <#{cfg.get('counting')}> \nTicket Log: <#{cfg.get('ticket_log')}> \nLeaderboard: <#{cfg.get('leaderboard')}> \nLeft Log: <#{cfg.get('left_log')}>"
    await interaction.response.send_message(embed=discord.Embed(title="⚙️ DASH Setup", description=desc or "Nothing set yet", color=0xAA00FF), ephemeral=True)
  
