import os
import random
import sqlite3
import time
import hashlib
from datetime import datetime, timezone
from urllib.parse import quote

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID", "").strip()
CONFESSION_CHANNEL_ID = int(os.getenv("CONFESSION_CHANNEL_ID", "0") or 0)
IDLE_CHANNEL_ID = int(os.getenv("IDLE_CHANNEL_ID", "0") or 0)
IDLE_HOURS = max(1, int(os.getenv("IDLE_HOURS", "3") or 3))
DB_FILE = os.getenv("SOCIAL_DB", "social_bot.sqlite3")

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

# Persistent data: messages, reputation, marriages, favourite emoji and daily rep limits.
db = sqlite3.connect(DB_FILE)
db.execute("PRAGMA journal_mode=WAL")
db.executescript("""
CREATE TABLE IF NOT EXISTS profiles (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, messages INTEGER NOT NULL DEFAULT 0,
 rep INTEGER NOT NULL DEFAULT 0, married_to INTEGER, favorite_emoji TEXT,
 PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS rep_log (
 guild_id INTEGER NOT NULL, giver_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
 day TEXT NOT NULL, PRIMARY KEY(guild_id,giver_id,target_id,day));
CREATE TABLE IF NOT EXISTS message_events (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, created_at REAL NOT NULL);
""")
db.commit()


def profile(guild_id: int, user_id: int):
    db.execute("INSERT OR IGNORE INTO profiles(guild_id,user_id) VALUES(?,?)", (guild_id, user_id))
    db.commit()
    return db.execute("SELECT messages,rep,married_to,favorite_emoji FROM profiles WHERE guild_id=? AND user_id=?", (guild_id, user_id)).fetchone()


def change_rep(guild_id: int, giver_id: int, target_id: int) -> bool:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        db.execute("INSERT INTO rep_log VALUES(?,?,?,?)", (guild_id, giver_id, target_id, day))
        profile(guild_id, target_id)
        db.execute("UPDATE profiles SET rep=rep+1 WHERE guild_id=? AND user_id=?", (guild_id, target_id))
        db.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def tenor_search(term: str) -> str:
    return "https://tenor.com/search/" + quote(term.replace(" ", "-") + "-gifs")


def guild_only(interaction: discord.Interaction) -> bool:
    return interaction.guild is not None


class SocialBot(commands.Bot):
    async def setup_hook(self):
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        if not idle_check.is_running():
            idle_check.start()

bot = SocialBot(command_prefix="!", intents=intents)
last_activity: dict[int, float] = {}
last_idle_message: dict[int, float] = {}
stories: dict[int, list[str]] = {}
active_games: dict[int, dict] = {}

@bot.event
async def on_ready():
    print(f"Общительный бот запущен: {bot.user} | серверов: {len(bot.guilds)}")

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    gid, uid = message.guild.id, message.author.id
    profile(gid, uid)
    db.execute("UPDATE profiles SET messages=messages+1 WHERE guild_id=? AND user_id=?", (gid, uid))
    db.execute("INSERT INTO message_events VALUES(?,?,?)", (gid, uid, time.time()))
    # Remember the most-used custom emoji (simple heuristic).
    emojis = [part for part in message.content.split() if part.startswith(":") and part.endswith(":")]
    if emojis:
        db.execute("UPDATE profiles SET favorite_emoji=? WHERE guild_id=? AND user_id=?", (emojis[0][:32], gid, uid))
    db.commit()
    last_activity[message.channel.id] = time.time()

    # Reply-based reputation: + or спасибо, only as a reply to another member.
    if message.reference and message.content.strip().lower() in {"+", "спасибо", "thanks"}:
        try:
            ref = message.reference.cached_message or await message.channel.fetch_message(message.reference.message_id)
            if ref.author.id != uid and not ref.author.bot:
                if change_rep(gid, uid, ref.author.id):
                    await message.add_reaction("💚")
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass

    low = message.content.lower()
    if "скучно" in low:
        await message.reply("Скучно? Ща исправим! Напиши `/topic` 😎", mention_author=False)
    elif "спокойной ночи" in low or "доброй ночи" in low:
        await message.reply("Сладких снов! 🌙✨ Пусть приснятся самые добрые сны!", mention_author=False)
    elif bot.user and bot.user in message.mentions:
        await message.reply(random.choice([
            f"Привет, {message.author.mention}! Как настроение?",
            f"Я здесь, {message.author.mention}! О чём поговорим?",
            "Кто-нибудь сказал моё имя? 😄", "Рад тебя видеть! Чем занимаешься?"
        ]), mention_author=False)
    await bot.process_commands(message)

@tasks.loop(minutes=5)
async def idle_check():
    if not IDLE_CHANNEL_ID:
        return
    channel = bot.get_channel(IDLE_CHANNEL_ID)
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return
    now = time.time()
    last = last_activity.get(channel.id, now)
    last_post = last_idle_message.get(channel.id, 0)
    if now - last >= IDLE_HOURS * 3600 and now - last_post >= IDLE_HOURS * 3600:
        await channel.send(random.choice([
            "Чёт тихо тут... Вы там живы? Рассказывайте, как день прошёл 👀",
            "Проверка активности! Кто-нибудь поделится чем-нибудь интересным? ☕",
            "Кажется, чат уснул. Давайте оживим его: что сегодня хорошего случилось? ✨"
        ]))
        last_idle_message[channel.id] = now

@idle_check.before_loop
async def before_idle_check():
    await bot.wait_until_ready()

# --- Existing commands ---
@bot.tree.command(name="hello", description="Поздороваться с ботом")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message(f"Привет, {interaction.user.mention}! Рад тебя видеть 😊")

@bot.tree.command(name="talk", description="Поговорить с ботом")
@app_commands.describe(message="Напиши что-нибудь")
async def talk(interaction: discord.Interaction, message: str):
    text = message.lower()
    if any(w in text for w in ["привет", "здравствуй", "хай", "ку"]):
        answer = "Привет-привет! Как проходит день? 👋"
    elif any(w in text for w in ["как дела", "как ты", "как настроение"]):
        answer = "У меня всё отлично — готов общаться! А у тебя как? 😄"
    elif any(w in text for w in ["спасибо", "благодарю"]):
        answer = "Всегда пожалуйста! ❤️"
    elif "шут" in text:
        answer = random.choice(["Почему программист не любит природу? Там слишком много багов. 🐛", "У компьютера плохое настроение? Наверное, опять не выспался — мало оперативки."])
    else:
        answer = random.choice(["Интересная тема! Расскажешь подробнее?", "Хм, а что ты сам об этом думаешь?", "Понял тебя! Что ещё интересного?", "Звучит любопытно 😎"])
    await interaction.response.send_message(answer)

@bot.tree.command(name="poll", description="Создать простой опрос с реакциями")
@app_commands.describe(question="Вопрос для участников")
async def poll(interaction: discord.Interaction, question: str):
    embed = discord.Embed(title="📊 Опрос", description=question, color=discord.Color.blurple())
    embed.set_footer(text=f"Опрос от {interaction.user.display_name}")
    await interaction.response.send_message(embed=embed)
    msg = await interaction.original_response()
    await msg.add_reaction("👍")
    await msg.add_reaction("👎")

@bot.tree.command(name="coin", description="Подбросить виртуальную монетку")
async def coin(interaction: discord.Interaction):
    await interaction.response.send_message(random.choice(["🪙 Орёл!", "🪙 Решка!"]))

@bot.tree.command(name="8ball", description="Получить случайный ответ")
@app_commands.describe(question="Задай вопрос")
async def eight_ball(interaction: discord.Interaction, question: str):
    await interaction.response.send_message(f"🎱 {random.choice(["Определённо да.", "Похоже на правду.", "Возможно.", "Спроси чуть позже.", "Скорее нет.", "Не рассчитывай на это."])}")

# --- 1. Icebreakers ---
TOPICS = ["Пицца с ананасами — преступление или шедевр?", "Куда бы ты отправился на машине времени?", "Какую суперспособность ты выбрал бы на один день?", "Что должно быть запрещено навсегда?", "Какой фильм заслуживает продолжения?", "Можно ли дружить с бывшими?", "Что важнее: талант или дисциплина?", "Какой самый странный вкус мороженого стоит попробовать?"]
TRUTHS = ["Какой самый кринжовый поступок ты совершал?", "Какую песню ты тайно обожаешь?", "Какую ложь ты говорил в детстве?", "Какой у тебя самый странный страх?"]
DARES = ["Напиши следующее сообщение только эмодзи.", "Поставь на 10 минут статус из трёх случайных слов.", "Отправь самый нелепый комплимент участнику чата.", "Расскажи анекдот, даже если он ужасный."]
DILEMMAS = [("Всегда говорить правду", "Всегда слышать правду"), ("Уметь летать", "Становиться невидимым"), ("Жить без музыки", "Жить без фильмов"), ("Путешествовать в прошлое", "Путешествовать в будущее")]
UNPOPULAR = ["Горячая еда вкуснее холодной даже летом.", "Пересматривать любимое лучше, чем искать новое.", "Голосовые сообщения чаще неудобны, чем полезны.", "Ананас на пицце — нормально.", "Понедельник не хуже воскресенья."]

@bot.tree.command(name="topic", description="Случайная тема для обсуждения (тема)")
async def topic(interaction: discord.Interaction):
    await interaction.response.send_message("💬 **Тема дня:** " + random.choice(TOPICS))

@bot.tree.command(name="truth_or_dare", description="Правда или действие (пвд)")
@app_commands.choices(kind=[app_commands.Choice(name="Правда", value="truth"), app_commands.Choice(name="Действие", value="dare")])
async def truth_or_dare(interaction: discord.Interaction, kind: app_commands.Choice[str] = None):
    mode = kind.value if kind else random.choice(["truth", "dare"])
    item = random.choice(TRUTHS if mode == "truth" else DARES)
    await interaction.response.send_message(f"🎲 **{'Правда' if mode == 'truth' else 'Действие'}:** {item}")

class VoteView(discord.ui.View):
    def __init__(self, left: str, right: str):
        super().__init__(timeout=300)
        self.left_votes, self.right_votes = set(), set()
        self.add_item(self.VoteButton(self, left, "left"))
        self.add_item(self.VoteButton(self, right, "right"))
    class VoteButton(discord.ui.Button):
        def __init__(self, parent, label, side):
            super().__init__(label=label[:80], style=discord.ButtonStyle.primary)
            self.parent_view, self.side = parent, side
        async def callback(self, interaction: discord.Interaction):
            self.parent_view.left_votes.discard(interaction.user.id)
            self.parent_view.right_votes.discard(interaction.user.id)
            (self.parent_view.left_votes if self.side == "left" else self.parent_view.right_votes).add(interaction.user.id)
            for button in self.parent_view.children:
                if isinstance(button, discord.ui.Button):
                    votes = self.parent_view.left_votes if button is self.parent_view.children[0] else self.parent_view.right_votes
                    button.label = f"{button.label.split(' · ')[0]} · {len(votes)}"
            await interaction.response.edit_message(view=self.parent_view)

@bot.tree.command(name="would_you_rather", description="Что бы ты выбрал? Голосование (или)")
async def would_you_rather(interaction: discord.Interaction):
    a, b = random.choice(DILEMMAS)
    view = VoteView(a, b)
    await interaction.response.send_message(f"🤔 **Что выберешь?**\n1️⃣ {a}\n2️⃣ {b}", view=view)

@bot.tree.command(name="confess", description="Анонимное признание в канал признаний (секрет)")
@app_commands.describe(text="Текст признания")
async def confess(interaction: discord.Interaction, text: str):
    if not CONFESSION_CHANNEL_ID:
        return await interaction.response.send_message("Администратор должен указать CONFESSION_CHANNEL_ID в .env.", ephemeral=True)
    channel = bot.get_channel(CONFESSION_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("Канал признаний не найден или недоступен.", ephemeral=True)
    embed = discord.Embed(title="🤫 Анонимное признание", description=text[:3900], color=discord.Color.purple())
    await channel.send(embed=embed)
    await interaction.response.send_message("Признание отправлено анонимно!", ephemeral=True)

@bot.tree.command(name="unpopular", description="Непопулярное мнение для голосования")
async def unpopular(interaction: discord.Interaction):
    embed = discord.Embed(title="🔥 Непопулярное мнение", description=random.choice(UNPOPULAR), color=discord.Color.orange())
    await interaction.response.send_message(embed=embed)
    msg = await interaction.original_response()
    await msg.add_reaction("👍")
    await msg.add_reaction("🤡")

# --- 2. Social interactions ---
ACTIONS = {
 "hug": ("обнял(а)", "hug"), "pat": ("погладил(а) по голове", "headpat"),
 "slap": ("дал(а) лёгкий шуточный лещ", "anime-slap"), "bite": ("кусьнул(а)", "anime-bite")
}

def add_action_command(name: str, phrase: str, gif: str):
    async def callback(interaction: discord.Interaction, user: discord.Member):
        if user.id == interaction.user.id:
            return await interaction.response.send_message("С собой так нельзя 😄", ephemeral=True)
        embed = discord.Embed(description=f"{interaction.user.mention} **{phrase}** {user.mention}!", color=discord.Color.random())
        embed.add_field(name="GIF", value=f"[Открыть анимацию]({tenor_search(gif)})")
        await interaction.response.send_message(embed=embed)
    callback.__name__ = f"{name}_command"
    bot.tree.command(name=name, description=f"{phrase.capitalize()} участника")(app_commands.describe(user="Кого выбрать")(callback))

for _name, (_phrase, _gif) in ACTIONS.items():
    add_action_command(_name, _phrase, _gif)

@bot.tree.command(name="ship", description="Шуточная совместимость двух участников")
async def ship(interaction: discord.Interaction, user1: discord.Member, user2: discord.Member):
    if user1.id == user2.id:
        return await interaction.response.send_message("Нужно выбрать двух разных участников 😄", ephemeral=True)
    pair = ":".join(map(str, sorted([user1.id, user2.id])))
    score = int(hashlib.sha256(pair.encode()).hexdigest()[:8], 16) % 101
    name1, name2 = user1.display_name.replace(" ", ""), user2.display_name.replace(" ", "")
    shipname = (name1[:max(1, len(name1)//2)] + name2[len(name2)//2:])[:32]
    forecast = "Идеальная пара! 💞" if score >= 85 else "Искра определённо есть! ✨" if score >= 60 else "Дружба — тоже прекрасный вариант! 🤝" if score >= 35 else "Пока что это сюжетный поворот... 😂"
    await interaction.response.send_message(f"💘 **{user1.display_name} × {user2.display_name}**\nСовместимость: **{score}%**\nШип-нейм: **{shipname}**\n{forecast}")

@bot.tree.command(name="marry", description="Заключить виртуальный брак с участником")
async def marry(interaction: discord.Interaction, user: discord.Member):
    if user.bot or user.id == interaction.user.id:
        return await interaction.response.send_message("Выбери другого участника, не бота и не себя 😄", ephemeral=True)
    a = profile(interaction.guild_id, interaction.user.id)
    b = profile(interaction.guild_id, user.id)
    if a[2] or b[2]:
        return await interaction.response.send_message("Кто-то из вас уже состоит в виртуальном браке. Сначала `/divorce`!", ephemeral=True)
    view = discord.ui.View(timeout=120)
    async def accept(i: discord.Interaction):
        if i.user.id != user.id:
            return await i.response.send_message("Это предложение адресовано не тебе!", ephemeral=True)
        if profile(i.guild_id, interaction.user.id)[2] or profile(i.guild_id, user.id)[2]:
            return await i.response.send_message("Похоже, кто-то уже успел вступить в брак.", ephemeral=True)
        db.execute("UPDATE profiles SET married_to=? WHERE guild_id=? AND user_id=?", (user.id, i.guild_id, interaction.user.id))
        db.execute("UPDATE profiles SET married_to=? WHERE guild_id=? AND user_id=?", (interaction.user.id, i.guild_id, user.id))
        db.commit()
        for child in view.children: child.disabled = True
        await i.response.edit_message(content=f"💍 Поздравляем! {interaction.user.mention} и {user.mention} теперь виртуальная пара!", view=view)
    async def decline(i: discord.Interaction):
        if i.user.id != user.id:
            return await i.response.send_message("Это предложение адресовано не тебе!", ephemeral=True)
        for child in view.children: child.disabled = True
        await i.response.edit_message(content=f"💔 {user.mention} отклонил(а) предложение.", view=view)
    yes = discord.ui.Button(label="Согласиться 💍", style=discord.ButtonStyle.success)
    no = discord.ui.Button(label="Отказать", style=discord.ButtonStyle.secondary)
    yes.callback, no.callback = accept, decline
    view.add_item(yes); view.add_item(no)
    await interaction.response.send_message(f"{user.mention}, {interaction.user.mention} предлагает тебе виртуальный брак!", view=view)

@bot.tree.command(name="divorce", description="Расторгнуть виртуальный брак")
async def divorce(interaction: discord.Interaction):
    row = profile(interaction.guild_id, interaction.user.id)
    partner = row[2]
    if not partner:
        return await interaction.response.send_message("Ты сейчас не состоишь в виртуальном браке.", ephemeral=True)
    db.execute("UPDATE profiles SET married_to=NULL WHERE guild_id=? AND user_id IN (?,?)", (interaction.guild_id, interaction.user.id, partner))
    db.commit()
    await interaction.response.send_message(f"💔 Виртуальный брак расторгнут. Свободная жизнь начинается!")

ROASTS = ["У тебя настолько мощная аура, что Wi-Fi рядом начинает лагать.", "Ты не опаздываешь — ты создаёшь интригу.", "Твой план настолько секретный, что даже ты его не знаешь."]
COMPLIMENTS = ["У тебя потрясающая энергетика! ✨", "С тобой чат становится уютнее! ❤️", "Ты крутой человек, не забывай об этом! 🌟", "У тебя отличный вкус и чувство юмора!"]
@bot.tree.command(name="roast", description="Добрая шуточная прожарка участника")
async def roast(interaction: discord.Interaction, user: discord.Member):
    await interaction.response.send_message(f"🔥 {user.mention}, {random.choice(ROASTS)} (всё по-доброму!)")
@bot.tree.command(name="compliment", description="Сделать участнику комплимент")
async def compliment(interaction: discord.Interaction, user: discord.Member):
    await interaction.response.send_message(f"💖 {user.mention}, {random.choice(COMPLIMENTS)}")

# --- 3. Group mini-games ---
WHO_QUESTIONS = ["Кто из нас первым попадёт в неловкую ситуацию?", "Кто вероятнее всего станет знаменитым?", "Кто дольше всех выживет на необитаемом острове?", "Кто первым уснёт на вечеринке?", "Кто из нас самый большой мем?"]
class WhoView(discord.ui.View):
    def __init__(self, members):
        super().__init__(timeout=180)
        self.votes = {}
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        select = discord.ui.Select(placeholder="Выбери участника...", options=options)
        async def choose(i: discord.Interaction):
            self.votes[i.user.id] = int(select.values[0])
            await i.response.send_message("Голос принят!", ephemeral=True)
        select.callback = choose
        self.add_item(select)

@bot.tree.command(name="who_is", description="Кто из нас...? Голосование (кто_из_нас)")
async def who_is(interaction: discord.Interaction):
    members = [m for m in interaction.guild.members if not m.bot]
    if len(members) < 2:
        return await interaction.response.send_message("Для игры нужно хотя бы два участника.", ephemeral=True)
    view = WhoView(members)
    await interaction.response.send_message("🙋 **" + random.choice(WHO_QUESTIONS) + "**\nГолосуйте в меню ниже!", view=view)

@bot.tree.command(name="story", description="Начать или продолжить общую историю (история)")
@app_commands.describe(sentence="Одно предложение для истории; оставь пустым, чтобы начать")
async def story(interaction: discord.Interaction, sentence: str = None):
    cid = interaction.channel_id
    if not sentence:
        stories[cid] = ["Однажды ночью в заброшенном супермаркете проснулся говорящий холодильник."]
        return await interaction.response.send_message("📖 Начало истории:\n" + stories[cid][0] + "\nТеперь каждый может добавить одно предложение командой `/story sentence:...`.")
    if cid not in stories:
        return await interaction.response.send_message("История ещё не начата. Используй `/story` без текста!", ephemeral=True)
    if len(stories[cid]) >= 30:
        finished = " ".join(stories.pop(cid))
        return await interaction.response.send_message("📚 **История завершена!**\n" + finished[:3900])
    stories[cid].append(sentence[:350])
    await interaction.response.send_message(f"✍️ **{interaction.user.display_name}:** {sentence[:350]}\nПредложений: {len(stories[cid])}/30")

class JoinGameView(discord.ui.View):
    def __init__(self, game_type: str, host_id: int):
        super().__init__(timeout=90)
        self.game_type, self.host_id, self.players = game_type, host_id, {}
        join = discord.ui.Button(label="Войти в игру", style=discord.ButtonStyle.success)
        start = discord.ui.Button(label="Раздать роли", style=discord.ButtonStyle.primary)
        async def do_join(i: discord.Interaction):
            if i.user.bot: return await i.response.send_message("Боты не играют 😄", ephemeral=True)
            self.players[i.user.id] = i.user
            await i.response.send_message("Ты в игре! Жди раздачи ролей.", ephemeral=True)
        async def do_start(i: discord.Interaction):
            if i.user.id != self.host_id: return await i.response.send_message("Начать игру может только создатель.", ephemeral=True)
            if len(self.players) < 3: return await i.response.send_message("Нужно минимум 3 игрока.", ephemeral=True)
            users = list(self.players.values())
            special = random.choice(users)
            secret_word = random.choice(["пицца", "космос", "дельфин", "кино", "велосипед", "пальма", "робот"])
            failed = []
            for member in users:
                if self.game_type == "mafia":
                    role = "Ты МАФИЯ! Не выдавай себя." if member.id == special.id else "Твоя роль: МИРНЫЙ ЖИТЕЛЬ. Попробуй вычислить мафию."
                else:
                    role = "Ты ШПИОН! Попробуй догадаться о секретном слове." if member.id == special.id else f"Твоя роль: мирный игрок. Секретное слово: **{secret_word}**. Не раскрывай его напрямую!"
                try: await member.send(f"🕵️ Игра началась! {role}")
                except discord.Forbidden: failed.append(member.display_name)
            for child in self.children: child.disabled = True
            msg = f"🎭 Роли отправлены в ЛС для {len(users)} игроков. Обсуждайте и пытайтесь вычислить шпиона!"
            if failed: msg += "\nНе удалось написать в ЛС: " + ", ".join(failed) + ". Разрешите личные сообщения от участников сервера."
            await i.response.edit_message(content=msg, view=self)
        join.callback, start.callback = do_join, do_start
        self.add_item(join); self.add_item(start)

@bot.tree.command(name="spy", description="Запустить игру Шпион с ролями в личных сообщениях")
async def spy(interaction: discord.Interaction):
    view = JoinGameView("spy", interaction.user.id)
    await interaction.response.send_message("🕵️ **Игра «Шпион»**\nНажмите «Войти в игру», затем создатель нажмёт «Раздать роли». Нужно минимум 3 игрока.", view=view)

@bot.tree.command(name="mafia", description="Запустить быструю игру с тайными ролями (мафия)")
async def mafia(interaction: discord.Interaction):
    view = JoinGameView("mafia", interaction.user.id)
    await interaction.response.send_message("🔪 **Быстрая ролевая игра**\nВойдите в игру, затем создатель раздаст роли в ЛС. Нужно минимум 3 игрока. (Упрощённый режим: один тайный игрок против остальных.)", view=view)

@bot.tree.command(name="duel", description="Устроить шуточную текстовую дуэль")
async def duel(interaction: discord.Interaction, user: discord.Member):
    if user.id == interaction.user.id or user.bot:
        return await interaction.response.send_message("Выбери другого участника 😄", ephemeral=True)
    outcomes = [f"кинул(а) в {user.mention} резиновой уткой и нанёс(ла) **40 урона** 🦆", f"отвлёк(ла) {user.mention} танцем и нанёс(ла) **25 урона** 🕺", f"попал(а) снежком в {user.mention} — **15 урона** ❄️", f"споткнулся(лась) на старте, а {user.mention} получил(а) победу без боя 😂"]
    await interaction.response.send_message(f"⚔️ {interaction.user.mention} против {user.mention}!\n{interaction.user.mention} {random.choice(outcomes)}")

# --- 4. Reputation and profiles ---
@bot.tree.command(name="rep", description="Повысить репутацию участнику (карма)")
async def rep(interaction: discord.Interaction, user: discord.Member):
    if user.bot or user.id == interaction.user.id:
        return await interaction.response.send_message("Нельзя повысить репутацию себе или боту.", ephemeral=True)
    if change_rep(interaction.guild_id, interaction.user.id, user.id):
        total = profile(interaction.guild_id, user.id)[1]
        await interaction.response.send_message(f"💚 {interaction.user.mention} повысил(а) репутацию {user.mention}! Теперь у него/неё **{total}** репутации.")
    else:
        await interaction.response.send_message("Ты уже повышал(а) репутацию этому участнику сегодня. Попробуй завтра!", ephemeral=True)

@bot.tree.command(name="profile", description="Показать социальный профиль участника (паспорт)")
@app_commands.describe(user="Участник; если не указан — ты")
async def profile_cmd(interaction: discord.Interaction, user: discord.Member = None):
    user = user or interaction.user
    messages, reputation, married_to, emoji = profile(interaction.guild_id, user.id)
    partner = interaction.guild.get_member(married_to) if married_to else None
    level = 1 + messages // 50
    embed = discord.Embed(title=f"🪪 Паспорт: {user.display_name}", color=discord.Color.blurple())
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="💬 Сообщения", value=str(messages))
    embed.add_field(name="⭐ Уровень общительности", value=str(level))
    embed.add_field(name="💚 Репутация", value=str(reputation))
    embed.add_field(name="💍 В браке", value=partner.mention if partner else "Свободен(на)", inline=True)
    embed.add_field(name="😎 Любимый смайлик", value=emoji or "Пока не определён", inline=True)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="top_chatters", description="Топ самых активных участников за неделю")
async def top_chatters(interaction: discord.Interaction):
    week_ago = time.time() - 7 * 24 * 3600
    rows = db.execute("SELECT user_id,COUNT(*) AS total FROM message_events WHERE guild_id=? AND created_at>=? GROUP BY user_id ORDER BY total DESC LIMIT 10", (interaction.guild_id, week_ago)).fetchall()
    if not rows:
        return await interaction.response.send_message("Пока статистики нет. Поговорите немного!", ephemeral=True)
    lines = []
    for n, (uid, count) in enumerate(rows, 1):
        member = interaction.guild.get_member(uid)
        if member: lines.append(f"**{n}.** {member.mention} — {count} сообщений")
    await interaction.response.send_message("🏆 **Топ болтунов**\n" + ("\n".join(lines) if lines else "Нет доступных участников."))

if not TOKEN:
    raise RuntimeError("Укажите DISCORD_TOKEN в файле .env")
bot.run(TOKEN)
