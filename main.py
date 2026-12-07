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
    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()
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
  
class ColorButton(discord.ui.Button):
    def __init__(self, slot: str, role_id: int, emoji: str):
        super().__init__(label=f"Color {slot}", emoji=emoji, style=discord.ButtonStyle.secondary, custom_id=f"color_{slot}")
        self.role_id = role_id
    async def callback(self, interaction: discord.Interaction):
        role = interaction.guild.get_role(self.role_id)
        if not role:
            return await interaction.response.send_message("That role was deleted. Ask an admin to re-link it.", ephemeral=True)
        for rid in get_color_role_ids(interaction.guild.id):
            r = interaction.guild.get_role(rid)
            if r and r in interaction.user.roles and r.id != self.role_id:
                await interaction.user.remove_roles(r)
        await interaction.user.add_roles(role)
        await interaction.response.send_message(f"You got {role.mention}", ephemeral=True)

class ColorView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=None)
        d = load(); cfg = d.get("config", {}).get(str(guild.id), {})
        for slot, rid in cfg.get("color_roles", {}).items():
            em = cfg.get("color_emojis", {}).get(slot, "🎨")
            self.add_item(ColorButton(slot, rid, em))

@bot.tree.command(name="colors", description="Post the color roles panel using YOUR roles")
@app_commands.checks.has_permissions(administrator=True)
async def colors_cmd(interaction: discord.Interaction):
    roles = get_color_roles(interaction.guild)
    if not roles:
        return await interaction.response.send_message("No color roles set yet. Admins: create roles in Server Settings, then run /set-color-role for each one.", ephemeral=True)
    d = load(); cfg = d.get("config", {}).get(str(interaction.guild.id), {})
    e = discord.Embed(title="🎨 Pick Your Color - DASH", description="Click a button to get your color. Only ONE at a time.", color=0xAA00FF)
    for slot, r in roles:
        em = cfg.get("color_emojis", {}).get(slot, "🎨")
        e.add_field(name=f"{em} {r.name}", value="Click to claim", inline=True)
    await interaction.response.send_message(embed=e, view=ColorView(interaction.guild))
    m = await interaction.original_response()
    for slot, r in roles:
        em = cfg.get("color_emojis", {}).get(slot, "🎨")
        try: await m.add_reaction(em)
        except: pass

@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id or not payload.guild_id: return
    guild = bot.get_guild(payload.guild_id)
    if not guild: return
    d = load(); cfg = d.get("config", {}).get(str(guild.id), {})
    for slot, em in cfg.get("color_emojis", {}).items():
        if str(payload.emoji) == em:
            rid = cfg.get("color_roles", {}).get(slot)
            role = guild.get_role(rid) if rid else None
            if not role: return
            member = guild.get_member(payload.user_id)
            if not member: return
            for other_id in get_color_role_ids(guild.id):
                other = guild.get_role(other_id)
                if other and other in member.roles and other.id != role.id:
                    await member.remove_roles(other)
            await member.add_roles(role)

@bot.tree.command(name="set-counting", description="Set counting channel")
@app_commands.checks.has_permissions(administrator=True)
async def set_counting(interaction: discord.Interaction, channel: discord.TextChannel):
    d = load(); d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})["counting"] = channel.id; save(d)
    await interaction.response.send_message(f"Counting set to {channel.mention}. Start with 1!")

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild: return
    d = load(); gid = str(message.guild.id); cfg = d.get("config", {}).get(gid, {})
    if cfg.get("counting") == message.channel.id:
        try: num = int(message.content.strip())
        except:
            try: await message.delete()
            except: pass
            return
        counts = d.setdefault("count", {}); last = d.setdefault("last_counter", {})
        expected = counts.get(gid, 0) + 1
        if message.author.id == last.get(gid):
            await message.delete()
            await message.channel.send(f"{message.author.mention} no double counting! Reset to 0.")
            counts[gid] = 0; last[gid] = None; save(d); return
        if num != expected:
            await message.channel.send(f"❌ Wrong! Expected **{expected}**. Reset to 0.")
            counts[gid] = 0; last[gid] = None; save(d); return
        if num % 10 == 0:
            roles = get_color_roles(message.guild)
            if roles:
                slot, required_role = random.choice(roles)
                if required_role not in message.author.roles:
                    await message.delete()
                    await message.channel.send(f"💣 **COLOR BOMB at {num}!** Only **{required_role.name}** could defuse it. {message.author.mention} had wrong color. Reset to 0!")
                    counts[gid] = 0; last[gid] = None; save(d); return
                else:
                    await message.add_reaction("💣")
                    await message.channel.send(f"💣 **DEFUSED!** {message.author.mention} defused Bomb {num} with **{required_role.name}**!")
                    d.setdefault("bombs", {})[str(message.author.id)] = d.get("bombs", {}).get(str(message.author.id), 0) + 1
        counts[gid] = num; last[gid] = message.author.id; save(d)
        await message.add_reaction("✅")
        return
    await bot.process_commands(message)

@bot.tree.command(name="clone-me", description="DASH clones you for 5 minutes")
async def clone_me(interaction: discord.Interaction):
    await interaction.response.send_message("Cloning you... check chat 👀", ephemeral=True)
    try:
        wh = await interaction.channel.create_webhook(name=interaction.user.display_name)
        await wh.send(content=f"Wait... am I the real {interaction.user.display_name} or the clone? 👀", username=interaction.user.display_name, avatar_url=interaction.user.display_avatar.url)
        await asyncio.sleep(300)
        await wh.delete()
    except Exception as e:
        await interaction.channel.send(f"Couldn't clone (need Manage Webhooks perm): {e}")
class TicketCategoryButton(discord.ui.Button):
    def __init__(self, cat):
        style = discord.ButtonStyle.danger if "report" in cat["name"].lower() else discord.ButtonStyle.primary
        super().__init__(label=cat["name"], emoji=cat["emoji"], style=style, custom_id=f"ticket_{cat['name']}")
        self.cat = cat
    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        for ch in guild.text_channels:
            if f"-ticket-{interaction.user.name.lower()}" in ch.name:
                return await interaction.response.send_message("You already have a ticket open bro, finish that first.", ephemeral=True)
        await interaction.response.send_message(f"{self.cat['emoji']} **{self.cat['name']} Ticket** - How urgent?\n🔴 Urgent (pings staff)\n🟡 Normal\n🟢 Chill", ephemeral=True, view=UrgencyView(self.cat["name"], self.cat["emoji"]))

class TicketOpenView(discord.ui.View):
    def __init__(self, guild_id):
        super().__init__(timeout=None)
        for cat in get_ticket_categories(guild_id):
            self.add_item(TicketCategoryButton(cat))

class UrgencyView(discord.ui.View):
    def __init__(self, cat, emoji): super().__init__(timeout=60); self.cat=cat; self.emoji=emoji
    @discord.ui.button(label="Urgent", emoji="🔴", style=discord.ButtonStyle.danger)
    async def u1(self, i, b): await self.make(i, "Urgent", "🔴", True)
    @discord.ui.button(label="Normal", emoji="🟡", style=discord.ButtonStyle.primary)
    async def u2(self, i, b): await self.make(i, "Normal", "🟡", False)
    @discord.ui.button(label="Chill", emoji="🟢", style=discord.ButtonStyle.success)
    async def u3(self, i, b): await self.make(i, "Chill", "🟢", False)
    async def make(self, interaction, urgency, u_emoji, ping_staff):
        d = load(); guild = interaction.guild; gid = str(guild.id); cfg = d.get("config", {}).get(gid, {})
        staff_role = get_staff_role(guild)
        overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False), interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True)}
        if staff_role: overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        ticket_id = len(d.get("tickets", {})) + 1
        ch = await guild.create_text_channel(name=f"{u_emoji}-ticket-{interaction.user.name.lower()}", overwrites=overwrites)
        mem_info = d.get("members", {}).get(gid, {}).get(str(interaction.user.id), {})
        inviter = f"<@{mem_info.get('inviter')}>" if mem_info.get('inviter') else "Unknown"
        color_roles = get_color_roles(guild)
        my_color = next((r.name for _, r in color_roles if r in interaction.user.roles), "No color yet")
        e = discord.Embed(title=f"{self.emoji} Ticket #{ticket_id} - {self.cat}", description=f"**Opened by:** {interaction.user.mention}\n**Color:** {my_color}\n**Invited By:** {inviter}\n**Urgency:** {urgency}\n**Joined:** {interaction.user.joined_at.strftime('%d/%m/%Y') if interaction.user.joined_at else 'Unknown'}", color=0xAA00FF)
        await ch.send(content=f"{staff_role.mention if staff_role and ping_staff else ''} {interaction.user.mention} staff will be with you!", embed=e, view=TicketControlView(ticket_id, interaction.user.id))
        d.setdefault("tickets", {})[str(ticket_id)] = {"user": interaction.user.id, "guild": gid, "channel": ch.id, "cat": self.cat, "opened_at": datetime.datetime.now().isoformat(), "claimed_by": None}
        save(d)
        await interaction.response.send_message(f"Ticket created! Go to {ch.mention}", ephemeral=True)

class TicketControlView(discord.ui.View):
    def __init__(self, tid, owner): super().__init__(timeout=None); self.tid=tid; self.owner=owner
    @discord.ui.button(label="Claim", emoji="✅", style=discord.ButtonStyle.success)
    async def claim(self, interaction, button):
        d = load(); t = d["tickets"].get(str(self.tid), {})
        t["claimed_by"] = interaction.user.id; save(d)
        await interaction.channel.edit(name=f"✅-claimed-by-{interaction.user.name.lower()}")
        await interaction.response.send_message(f"{interaction.user.mention} claimed this ticket. You're in good hands!")
    @discord.ui.button(label="Close", emoji="🔒", style=discord.ButtonStyle.danger)
    async def close(self, interaction, button):
        await interaction.response.send_message("Closing... please rate staff 1-5 ⭐", view=RatingView(self.tid, self.owner))
    @discord.ui.button(label="Add User", emoji="➕", style=discord.ButtonStyle.secondary)
    async def add(self, interaction, button):
        await interaction.response.send_message("Use `/ticket-add @user` to add someone.", ephemeral=True)

class RatingView(discord.ui.View):
    def __init__(self, tid, owner): super().__init__(timeout=120); self.tid=tid; self.owner=owner
    @discord.ui.button(label="⭐", style=discord.ButtonStyle.secondary)
    async def r1(self, i, b): await self.rate(i, 1)
    @discord.ui.button(label="⭐⭐", style=discord.ButtonStyle.secondary)
    async def r2(self, i, b): await self.rate(i, 2)
    @discord.ui.button(label="⭐⭐⭐", style=discord.ButtonStyle.secondary)
    async def r3(self, i, b): await self.rate(i, 3)
    @discord.ui.button(label="⭐⭐⭐⭐", style=discord.ButtonStyle.secondary)
    async def r4(self, i, b): await self.rate(i, 4)
    @discord.ui.button(label="⭐⭐⭐⭐⭐", style=discord.ButtonStyle.secondary)
    async def r5(self, i, b): await self.rate(i, 5)
    async def rate(self, interaction, stars):
        d = load(); t = d["tickets"].get(str(self.tid), {})
        claimer = t.get("claimed_by")
        if claimer:
            d.setdefault("staff_ratings", {}).setdefault(str(claimer), []).append(stars); save(d)
        msgs = []
        async for m in interaction.channel.history(limit=200):
            msgs.append(f"{m.author}: {m.content}")
        transcript = "\n".join(reversed(msgs))
        cfg = d.get("config", {}).get(str(interaction.guild.id), {})
        if cfg.get("ticket_log"):
            log_ch = interaction.guild.get_channel(cfg["ticket_log"])
            if log_ch:
                await log_ch.send(f"🎫 Ticket #{self.tid} closed. Category: {t.get('cat')}. Rated {'⭐'*stars} by <@{self.owner}>. Claimed by <@{claimer}>.")
                try:
                    with open(f"ticket-{self.tid}.txt","w", encoding="utf-8") as f: f.write(transcript)
                    await log_ch.send(file=discord.File(f"ticket-{self.tid}.txt"))
                except: pass
        if cfg.get("leaderboard"):
            lb_ch = interaction.guild.get_channel(cfg["leaderboard"])
            if lb_ch:
                ratings = d.get("staff_ratings", {})
                sorted_staff = sorted(ratings.items(), key=lambda x: sum(x[1])/len(x[1]) if x[1] else 0, reverse=True)[:5]
                desc = ""
                for uid, arr in sorted_staff:
                    avg = sum(arr)/len(arr) if arr else 0
                    desc += f"<@{uid}> - {avg:.1f} ⭐ ({len(arr)} tickets)\n"
                await lb_ch.send(embed=discord.Embed(title="🏆 Staff Leaderboard", description=desc or "No ratings yet", color=0xFFD700))
        try:
            user = await bot.fetch_user(self.owner)
            await user.send(f"Your ticket #{self.tid} closed. Thanks for rating {stars} stars!")
        except: pass
        await interaction.response.send_message(f"Thanks! Rated {stars} stars. Closing channel in 5s...")
        await asyncio.sleep(5)
        try: await interaction.channel.delete()
        except: pass

@bot.tree.command(name="ticket-panel", description="Post ticket panel using YOUR categories")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_panel(interaction: discord.Interaction):
    cats = get_ticket_categories(str(interaction.guild.id))
    desc = "Need help? Click below. Fast, private, rated.\n\n"
    for c in cats: desc += f"{c['emoji']} {c['name']}\n"
    await interaction.response.send_message(embed=discord.Embed(title="🎫 DASH Tickets", description=desc, color=0xAA00FF), view=TicketOpenView(str(interaction.guild.id)))

@bot.tree.command(name="set-ticket-log", description="Set where closed tickets log")
@app_commands.checks.has_permissions(administrator=True)
async def set_ticket_log(interaction: discord.Interaction, channel: discord.TextChannel):
    d = load(); d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})["ticket_log"] = channel.id; save(d)
    await interaction.response.send_message(f"✅ Ticket log set to {channel.mention}")

@bot.tree.command(name="set-staff-leaderboard", description="Set staff leaderboard channel")
@app_commands.checks.has_permissions(administrator=True)
async def set_lb(interaction: discord.Interaction, channel: discord.TextChannel):
    d = load(); d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})["leaderboard"] = channel.id; save(d)
    await interaction.response.send_message(f"✅ Staff leaderboard set to {channel.mention}")

@bot.tree.command(name="set-left-log", description="Set left log channel")
@app_commands.checks.has_permissions(administrator=True)
async def set_left_log(interaction: discord.Interaction, channel: discord.TextChannel):
    d = load(); d.setdefault("config", {}).setdefault(str(interaction.guild.id), {})["left_log"] = channel.id; save(d)
    await interaction.response.send_message(f"✅ Left log set to {channel.mention}")

@bot.tree.command(name="staff-top", description="See staff leaderboard")
async def staff_top(interaction: discord.Interaction):
    d = load(); ratings = d.get("staff_ratings", {})
    sorted_staff = sorted(ratings.items(), key=lambda x: sum(x[1])/len(x[1]) if x[1] else 0, reverse=True)[:5]
    desc = ""
    for uid, arr in sorted_staff:
        avg = sum(arr)/len(arr) if arr else 0
        desc += f"<@{uid}> - {avg:.1f} ⭐ ({len(arr)} tickets)\n"
    await interaction.response.send_message(embed=discord.Embed(title="🏆 Staff Leaderboard", description=desc or "No ratings yet", color=0xFFD700))

@bot.tree.command(name="ticket-add", description="Add user to ticket")
async def ticket_add(interaction: discord.Interaction, user: discord.User):
    await interaction.channel.set_permissions(user, view_channel=True, send_messages=True)
    await interaction.response.send_message(f"Added {user.mention}")

@bot.tree.command(name="help", description="See all DASH commands")
async def help_cmd(interaction: discord.Interaction):
    e = discord.Embed(title="⚡ DASH - All Commands", description="Everything DASH can do. Admins set everything up, members just use it.", color=0xAA00FF)
    e.set_thumbnail(url=bot.user.display_avatar.url)
    e.add_field(name="🎨 Colors - For Everyone", value="`/colors` - Panel is posted by admin\nClick button OR react to get your color\nYou can only have ONE color at a time", inline=False)
    e.add_field(name="🔢 Counting + Color Bomb - For Everyone", value="Just count in #counting: 1, 2, 3...\nEvery 10 = COLOR BOMB - only the right color can defuse it\nWrong color = reset to 0", inline=False)
    e.add_field(name="👯 Fun - For Everyone", value="`/clone-me` - DASH clones you for 5 mins\n`/left` - See last 10 leavers + who invited them\n`/left @user` - Check one person\n`/staff-top` - See best staff by rating", inline=False)
    e.add_field(name="🎫 Tickets - For Everyone", value="Click a button in #tickets panel\nPick urgency: 🔴 Urgent / 🟡 Normal / 🟢 Chill\nRate staff 1-5 ⭐ when it closes", inline=False)
    e.add_field(name="⚙️ Setup - Admins Only", value="`/set-color-role` - Link YOUR role to a color slot\n`/remove-color-role` - Unlink a slot\n`/set-staff-role` - Link YOUR staff role\n`/set-ticket-category` - Add YOUR ticket category\n`/remove-ticket-category` - Remove a category\n`/set-counting` - Set counting channel\n`/set-ticket-log` - Set ticket log channel\n`/set-staff-leaderboard` - Set leaderboard channel\n`/set-left-log` - Set left log channel\n`/colors` - Post color panel\n`/ticket-panel` - Post ticket panel\n`/setup-info` - See what's linked\n`/ticket-add @user` - Add someone to a ticket", inline=False)
    e.add_field(name="💡 How Admins Set It Up", value="1. Create roles in Server Settings\n2. `/set-color-role 1 @Red 🔴` etc\n3. `/set-staff-role @Mod`\n4. `/set-ticket-category 1 Report 🚨` etc\n5. Post panels + set channels", inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)

keep_alive()
bot.run(TOKEN)
