import io
import sys
import asyncio
import sqlite3
import discord
from discord.ext import commands
from discord import app_commands, ui
import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps
import matplotlib.pyplot as plt
import numpy as np
import yt_dlp

# Fix console encoding on Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


TOKEN = 'MTUwMzAwNDc0ODYxNjU2ODg3Mg.GRT_2G.EqO3I1m0DMjRXj98GVh0tYcXL_WXyin3tuYj1Q'
BROADCAST_CHANNEL_IDS = [1467963498309877833, 1483898060701565148]
XP_COMMAND_CHANNELS = [1491008043616440390, 1136171227908673537]
XP_LEADERBOARD_CHANNEL = 1491032324974973068
XP_ADMIN_ROLE_ID = 1413840591799844874
RUVP_ROLE_ID = 1475439197644128450
SSO_RECRUIT_CHANNEL_ID = 1496174918344380547
SSO_CATEGORY_ID = 1503066067172462763
ACCEPT_ROLES_IDS = [
    1486020584214106213, 1486045168909160683, 1470858372072079392,
    1470861519729332337, 1470856841654308925, 1470856083588255764,
    1470870646018805983, 1491006037161934978
]

RANKS_DATA = {
    'Рекрут': {'role': 1486045168909160683, 'cat': 1486020584214106213},
    'Солдат': {'role': 1135289836845158438, 'cat': 1486020584214106213},
    'Старший солдат': {'role': 1135289836819984456, 'cat': 1486020584214106213},
    'Сержант': {'role': 1135289836887081000, 'cat': 1413832024866820096},
    'Штаб сержант': {'role': 1135289836845158439, 'cat': 1413832024866820096},
    'Лейтенант': {'role': 1135289836887081002, 'cat': 1413845691540836413},
    'Старший Лейтенант': {'role': 1135289836887081004, 'cat': 1413845691540836413},
    'Капитан': {'role': 1135289836887081005, 'cat': 1413832064918093874},
    'Майор': {'role': 1135289836887081006, 'cat': 1413832064918093874},
    'Подполковник': {'role': 1413801423237288040, 'cat': 1413832064918093874},
    'Полковник': {'role': 1413801437149790239, 'cat': 1413832064918093874},
}

ALL_RANK_ROLES = [data['role'] for data in RANKS_DATA.values()]
ALL_CATEGORY_ROLES = [
    1486020584214106213, # Рядовой
    1413832024866820096, # Сержантский
    1413845691540836413, # Офицерский
    1413832064918093874  # Старший офицерский
]

VYGOVOR_HEADER_ID = 1470858372072079392
VYGOVOR_ROLES = {
    'Выговор [1/3]': 1135289836845158430,
    'Выговор [2/3]': 1135289836845158431,
    'Выговор [3/3]': 1135289836845158432,
    'Строгий Выговор [1/2]': 1135289836845158433,
    'Строгий Выговор [2/2]': 1135289836845158434,
}

intents = discord.Intents.default()
intents.message_content = True
intents.members = True


bot = commands.Bot(command_prefix='!', intents=intents)


# ═══════════════════════════════════════════
#  Музыкальный движок
# ═══════════════════════════════════════════

ytdl_format_options = {
    'format': 'bestaudio/best',
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': False,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0'
}

import os

ffmpeg_path = os.path.join(os.getcwd(), 'ffmpeg.exe')

ffmpeg_options = {
    'options': '-vn',
    'executable': ffmpeg_path
}

ytdl = yt_dlp.YoutubeDL(ytdl_format_options)

class YTDLSource(discord.PCMVolumeTransformer):
    def __init__(self, source, *, data, volume=0.3): # Снизил дефолтную громкость
        super().__init__(source, volume)
        self.data = data
        self.title = data.get('title')
        self.url = data.get('url')

    @classmethod
    async def from_url(cls, url, *, loop=None, stream=False):
        loop = loop or asyncio.get_event_loop()
        data = await loop.run_in_executor(None, lambda: ytdl.extract_info(url, download=not stream))
        
        if 'entries' in data:
            data = data['entries'][0]

        filename = data['url'] if stream else ytdl.prepare_filename(data)
        return cls(discord.FFmpegPCMAudio(filename, **ffmpeg_options), data=data)


# ═══════════════════════════════════════════
#  Система Авто-приглушения (Ducking)
# ═══════════════════════════════════════════

@bot.event
async def on_voice_state_update(member, before, after):
    # Если это не бот и человек находится в том же канале, что и бот
    if member.bot:
        return
        
    voice_client = member.guild.voice_client
    if not voice_client or not voice_client.is_playing():
        return
        
    # Если бот и пользователь в одном канале
    if voice_client.channel == after.channel or voice_client.channel == before.channel:
        # Проверяем, "активен" ли пользователь (микрофон включен)
        is_active = not after.self_mute and not after.mute
        
        # Считаем количество активных людей в канале (кроме бота)
        active_speakers = [m for m in voice_client.channel.members if not m.bot and not m.voice.self_mute and not m.voice.mute]
        
        if len(active_speakers) > 0:
            # Если кто-то "готов говорить", приглушаем до 5%
            if voice_client.source:
                voice_client.source.volume = 0.05
        else:
            # Если все молчат/замучены, возвращаем на 30%
            if voice_client.source:
                voice_client.source.volume = 0.3


@bot.tree.command(name='play', description='Сыграть музыку из YouTube')
@app_commands.describe(search='Название трека или ссылка')
async def play_command(interaction: discord.Interaction, search: str):
    await interaction.response.defer()
    
    if not interaction.user.voice:
        await interaction.followup.send("❌ Вы должны находиться в голосовом канале!", ephemeral=True)
        return

    channel = interaction.user.voice.channel
    voice_client = interaction.guild.voice_client

    try:
        if voice_client is None or not voice_client.is_connected():
            voice_client = await channel.connect()
            await asyncio.sleep(0.5)
        elif voice_client.channel != channel:
            await voice_client.move_to(channel)
            await asyncio.sleep(0.5)

        player = await YTDLSource.from_url(search, loop=bot.loop, stream=True)
        
        if voice_client.is_playing():
            voice_client.stop()
            
        voice_client.play(player, after=lambda e: print(f'Player error: {e}') if e else None)
        await interaction.followup.send(f'🎶 Сейчас играет: **{player.title}**')
    except Exception as e:
        await interaction.followup.send(f"❌ Ошибка воспроизведения: {e}")

@bot.tree.command(name='stop', description='Остановить музыку и покинуть канал')
async def stop_command(interaction: discord.Interaction):
    if interaction.guild.voice_client:
        await interaction.guild.voice_client.disconnect()
        await interaction.response.send_message("⏹️ Музыка остановлена, бот покинул канал.")
    else:
        await interaction.response.send_message("❌ Бот не находится в голосовом канале.", ephemeral=True)

@bot.tree.command(name='skip', description='Пропустить текущий трек')
async def skip_command(interaction: discord.Interaction):
    if interaction.guild.voice_client and interaction.guild.voice_client.is_playing():
        interaction.guild.voice_client.stop()
        await interaction.response.send_message("⏭️ Трек пропущен.")
    else:
        await interaction.response.send_message("❌ Сейчас ничего не играет.", ephemeral=True)


# ═══════════════════════════════════════════
#  База данных XP
# ═══════════════════════════════════════════
def init_db():
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    # Таблица XP
    c.execute('''
        CREATE TABLE IF NOT EXISTS xp (
            user_id INTEGER PRIMARY KEY,
            xp INTEGER DEFAULT 0
        )
    ''')
    
    # Таблица для счетчиков (тикеты и т.д.)
    c.execute('''
        CREATE TABLE IF NOT EXISTS counters (
            name TEXT PRIMARY KEY,
            value INTEGER DEFAULT 0
        )
    ''')
    
    # Инициализируем настройки если их нет
    c.execute("INSERT OR IGNORE INTO counters (name, value) VALUES ('sso_tickets', 0)")
    c.execute("INSERT OR IGNORE INTO counters (name, value) VALUES ('sso_locked', 0)")
    
    c.execute('''CREATE TABLE IF NOT EXISTS xp_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount INTEGER,
        reason TEXT,
        given_by INTEGER,
        action TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Таблица для истории выговоров
    c.execute('''CREATE TABLE IF NOT EXISTS reprimands_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        type TEXT,
        reason TEXT,
        given_by INTEGER,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Таблица для времени в голосе
    c.execute('''CREATE TABLE IF NOT EXISTS voice_time (
        user_id INTEGER PRIMARY KEY,
        seconds INTEGER DEFAULT 0
    )''')
    
    conn.commit()
    conn.close()


def update_voice_time(user_id, seconds):
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('INSERT INTO voice_time (user_id, seconds) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET seconds = seconds + ?',
              (user_id, seconds, seconds))
    conn.commit()
    conn.close()


def get_voice_time(user_id):
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('SELECT seconds FROM voice_time WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0


def log_reprimand(user_id, rep_type, reason, given_by):
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('INSERT INTO reprimands_log (user_id, type, reason, given_by) VALUES (?, ?, ?, ?)',
              (user_id, rep_type, reason, given_by))
    conn.commit()
    conn.close()


def get_reprimand_history(user_id, limit=5):
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('SELECT type, reason, given_by, timestamp FROM reprimands_log WHERE user_id = ? ORDER BY id DESC LIMIT ?',
              (user_id, limit))
    rows = c.fetchall()
    conn.close()
    return rows


def get_xp(user_id: int) -> int:
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('SELECT xp FROM xp WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0


def add_xp(user_id: int, amount: int) -> int:
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('INSERT OR IGNORE INTO xp (user_id, xp) VALUES (?, 0)', (user_id,))
    c.execute('UPDATE xp SET xp = xp + ? WHERE user_id = ?', (amount, user_id))
    c.execute('SELECT xp FROM xp WHERE user_id = ?', (user_id,))
    new_xp = c.fetchone()[0]
    conn.commit()
    conn.close()
    return new_xp


def remove_xp(user_id: int, amount: int) -> int:
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('INSERT OR IGNORE INTO xp (user_id, xp) VALUES (?, 0)', (user_id,))
    c.execute('UPDATE xp SET xp = MAX(0, xp - ?) WHERE user_id = ?', (amount, user_id))
    c.execute('SELECT xp FROM xp WHERE user_id = ?', (user_id,))
    new_xp = c.fetchone()[0]
    conn.commit()
    conn.close()
    return new_xp


def log_xp_action(user_id: int, amount: int, reason: str, given_by: int, action: str):
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute(
        'INSERT INTO xp_log (user_id, amount, reason, given_by, action) VALUES (?, ?, ?, ?, ?)',
        (user_id, amount, reason, given_by, action)
    )
    conn.commit()
    conn.close()


def get_all_xp() -> list:
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute('SELECT user_id, xp FROM xp WHERE xp > 0 ORDER BY xp DESC')
    rows = c.fetchall()
    conn.close()
    return rows


def get_xp_history(user_id: int, limit: int = 10) -> list:
    conn = sqlite3.connect('army.db')
    c = conn.cursor()
    c.execute(
        'SELECT amount, reason, given_by, action, timestamp FROM xp_log WHERE user_id = ? ORDER BY id DESC LIMIT ?',
        (user_id, limit)
    )
    rows = c.fetchall()
    conn.close()
    return rows


# ═══════════════════════════════════════════
#  Обновление таблицы лидеров XP
# ═══════════════════════════════════════════
leaderboard_message_id = None


async def update_xp_leaderboard():
    """Обновляет таблицу XP в канале реестра."""
    global leaderboard_message_id

    channel = bot.get_channel(XP_LEADERBOARD_CHANNEL)
    if not channel:
        return

    all_xp = get_all_xp()
    total_xp = sum(xp for _, xp in all_xp)

    # Формируем текст
    if all_xp:
        lines = ['# Реестер опыта  ']
        for user_id, xp in all_xp[:25]:  # Топ 25
            member = channel.guild.get_member(user_id)
            name = member.display_name if member else f'ID: {user_id}'
            lines.append(f'- {name} `{xp} XP`')

        content = '\n'.join(lines)
        content += f'\n\n**Всего участников:** `{len(all_xp)}`\n**Общий опыт сервера:** `{total_xp} XP`'
    else:
        content = '# Реестер опыта  \n*Пока нет данных об опыте*'

    # Обновляем или создаём сообщение
    if leaderboard_message_id:
        try:
            msg = await channel.fetch_message(leaderboard_message_id)
            await msg.edit(content=content, embed=None)
            return
        except (discord.NotFound, discord.HTTPException):
            leaderboard_message_id = None

    # Удаляем старые сообщения бота
    async for msg in channel.history(limit=50):
        if msg.author == bot.user:
            await msg.delete()

    new_msg = await channel.send(content=content)
    leaderboard_message_id = new_msg.id


# ═══════════════════════════════════════════
#  Slash-команды XP
# ═══════════════════════════════════════════
xp_group = app_commands.Group(name='xp', description='Система опыта')


@xp_group.command(name='give', description='Выдать опыт участнику')
@app_commands.describe(
    user='Участник, которому выдать опыт',
    amount='Количество опыта',
    reason='Причина выдачи'
)
async def xp_give(
    interaction: discord.Interaction,
    user: discord.User,
    amount: app_commands.Range[int, 1, 100000],
    reason: str
):
    # Проверка канала
    if interaction.channel_id not in XP_COMMAND_CHANNELS:
        channels_str = ", ".join([f"<#{cid}>" for cid in XP_COMMAND_CHANNELS])
        await interaction.response.send_message(
            f'❌ Эта команда доступна только в: {channels_str}',
            ephemeral=True
        )
        return

    # Проверка прав (админ или специальная роль)
    has_role = isinstance(interaction.user, discord.Member) and XP_ADMIN_ROLE_ID in [r.id for r in getattr(interaction.user, "roles", [])]
    if not interaction.user.guild_permissions.administrator and not has_role:
        await interaction.response.send_message(
            '❌ У вас нет нужной роли для выдачи опыта!',
            ephemeral=True
        )
        return

    if user.bot:
        await interaction.response.send_message('❌ Нельзя выдать опыт боту!', ephemeral=True)
        return

    await interaction.response.defer()

    new_xp = add_xp(user.id, amount)
    log_xp_action(user.id, amount, reason, interaction.user.id, 'give')

    msg_text = f'{interaction.user.mention} выдал {amount} xp пользователю {user.mention} по причине: {reason}'
    
    main_log_channel_id = 1491008043616440390
    
    if interaction.channel_id == main_log_channel_id:
        await interaction.followup.send(content=msg_text)
    else:
        # В дополнительном канале пишем коротко
        await interaction.followup.send(content="✅ Успешно выдано!")
        # В основной канал отправляем полный лог
        main_log_channel = bot.get_channel(main_log_channel_id)
        if main_log_channel:
            await main_log_channel.send(content=msg_text)

    # Обновляем таблицу лидеров
    await update_xp_leaderboard()


@xp_group.command(name='remove', description='Снять опыт у участника')
@app_commands.describe(
    user='Участник, у которого снять опыт',
    amount='Количество опыта',
    reason='Причина снятия'
)
async def xp_remove(
    interaction: discord.Interaction,
    user: discord.User,
    amount: app_commands.Range[int, 1, 100000],
    reason: str
):
    if interaction.channel_id not in XP_COMMAND_CHANNELS:
        channels_str = ", ".join([f"<#{cid}>" for cid in XP_COMMAND_CHANNELS])
        await interaction.response.send_message(
            f'❌ Эта команда доступна только в: {channels_str}',
            ephemeral=True
        )
        return

    # Проверка прав (админ или специальная роль)
    has_role = isinstance(interaction.user, discord.Member) and XP_ADMIN_ROLE_ID in [r.id for r in getattr(interaction.user, "roles", [])]
    if not interaction.user.guild_permissions.administrator and not has_role:
        await interaction.response.send_message(
            '❌ У вас нет нужной роли для снятия опыта!',
            ephemeral=True
        )
        return

    if user.bot:
        await interaction.response.send_message('❌ Нельзя снять опыт у бота!', ephemeral=True)
        return

    await interaction.response.defer()

    old_xp = get_xp(user.id)
    new_xp = remove_xp(user.id, amount)
    actual_removed = old_xp - new_xp
    log_xp_action(user.id, actual_removed, reason, interaction.user.id, 'remove')

    msg_text = f'{interaction.user.mention} снял {actual_removed} xp у пользователя {user.mention} по причине: {reason}'
    
    main_log_channel_id = 1491008043616440390
    
    if interaction.channel_id == main_log_channel_id:
        await interaction.followup.send(content=msg_text)
    else:
        # В дополнительном канале пишем коротко
        await interaction.followup.send(content="✅ Успешно снято!")
        # В основной канал отправляем полный лог
        main_log_channel = bot.get_channel(main_log_channel_id)
        if main_log_channel:
            await main_log_channel.send(content=msg_text)

    # Обновляем таблицу лидеров
    await update_xp_leaderboard()


@xp_group.command(name='info', description='Проверить опыт участника')
@app_commands.describe(user='Участник (оставьте пустым для проверки своего)')
async def xp_info(
    interaction: discord.Interaction,
    user: discord.User = None
):
    target = user or interaction.user
    xp = get_xp(target.id)
    await interaction.response.send_message(f'Опыт: {xp}', ephemeral=True)


@bot.tree.command(name='профиль', description='Посмотреть свое личное дело (карточка)')
@app_commands.describe(member='Участник (оставьте пустым для себя)')
async def profile_command(interaction: discord.Interaction, member: discord.Member = None):
    await interaction.response.defer()
    target = member or interaction.user
    xp = get_xp(target.id)
    
    # Определяем звание по ролям
    rank_name = "Рядовой"
    for r_name, data in RANKS_DATA.items():
        if any(r.id == data['role'] for r in target.roles):
            rank_name = r_name
            break
            
    # Определяем выговоры
    reprimands = []
    for name, r_id in VYGOVOR_ROLES.items():
        if any(r.id == r_id for r in target.roles):
            reprimands.append(name)
    
    try:
        # Пытаемся открыть фон
        try:
            base = Image.open("assets/background.png").convert("RGBA")
        except:
            # Если фона нет, создаем темный холст
            base = Image.new("RGBA", (1200, 600), (43, 45, 49, 255))
            
        draw = ImageDraw.Draw(base)
        
        # Шрифты (стандартные пути для Windows)
        font_path = "C:/Windows/Fonts/arialbd.ttf" # Bold Arial
        try:
            font_title = ImageFont.truetype(font_path, 70)
            font_main = ImageFont.truetype(font_path, 45)
            font_small = ImageFont.truetype(font_path, 35)
        except:
            font_title = font_main = font_small = ImageFont.load_default()

        # Загрузка и отрисовка аватара
        avatar_url = target.display_avatar.url
        async with aiohttp.ClientSession() as session:
            async with session.get(str(avatar_url)) as resp:
                if resp.status == 200:
                    avatar_bytes = await resp.read()
                    avatar_img = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
                    avatar_img = avatar_img.resize((350, 350))
                    
                    # Маска для круга
                    mask = Image.new("L", (350, 350), 0)
                    mask_draw = ImageDraw.Draw(mask)
                    mask_draw.ellipse((0, 0, 350, 350), fill=255)
                    
                    # Рамка для аватара
                    draw.ellipse((45, 120, 405, 480), outline=(241, 196, 15), width=8)
                    base.paste(avatar_img, (50, 125), mask)

        # Отрисовка текста
        # Создаем полупрозрачную подложку для текста (Glassmorphism)
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.rounded_rectangle((430, 110, 1150, 530), radius=20, fill=(0, 0, 0, 160))
        base = Image.alpha_composite(base, overlay)
        draw = ImageDraw.Draw(base)

        # Заголовок
        draw.text((460, 130), "ЛИЧНОЕ ДЕЛО", font=font_title, fill=(255, 165, 0)) # Оранжевый заголовок
        
        # Инфо
        draw.text((460, 230), f"НИКНЕЙМ:", font=font_small, fill=(200, 200, 200))
        # Ограничение длины ника
        nick = target.display_name.upper()
        if len(nick) > 25: nick = nick[:22] + "..."
        draw.text((460, 270), nick, font=font_main, fill=(255, 255, 255))
        
        # Линия-разделитель
        draw.line((460, 335, 1120, 335), fill=(255, 165, 0, 100), width=2)
        
        draw.text((460, 355), f"ЗВАНИЕ:", font=font_small, fill=(200, 200, 200))
        draw.text((460, 395), f"{rank_name.upper()}", font=font_main, fill=(255, 255, 255))
        
        draw.text((820, 355), f"БОЕВОЙ ОПЫТ:", font=font_small, fill=(200, 200, 200))
        draw.text((820, 395), f"{xp} XP", font=font_main, fill=(255, 255, 255))
        
        # Выговоры внизу (в столбик)
        if reprimands:
            draw.text((460, 460), "ДИСЦИПЛИНА:", font=font_small, fill=(255, 69, 0))
            y_offset = 495
            for rep in reprimands:
                draw.text((480, y_offset), f"• {rep}", font=font_small, fill=(255, 255, 255))
                y_offset += 35
        else:
            draw.text((460, 470), "🛡 СТАТУС: ЧИСТО", font=font_small, fill=(50, 205, 50))

        # Сохранение
        buf = io.BytesIO()
        base.save(buf, format="PNG")
        buf.seek(0)
        
        file = discord.File(buf, filename=f"profile_{target.id}.png")
        await interaction.followup.send(file=file)
        
    except Exception as e:
        await interaction.followup.send(f"❌ Ошибка генерации: {e}")



@bot.tree.command(name='повысить', description='Повысить участника в звании')
@app_commands.describe(member='Участник для повышения', rank='Новое звание')
@app_commands.choices(rank=[
    app_commands.Choice(name='Рекрут', value='Рекрут'),
    app_commands.Choice(name='Солдат', value='Солдат'),
    app_commands.Choice(name='Старший солдат', value='Старший солдат'),
    app_commands.Choice(name='Сержант', value='Сержант'),
    app_commands.Choice(name='Штаб сержант', value='Штаб сержант'),
    app_commands.Choice(name='Лейтенант', value='Лейтенант'),
    app_commands.Choice(name='Старший Лейтенант', value='Старший Лейтенант'),
    app_commands.Choice(name='Капитан', value='Капитан'),
    app_commands.Choice(name='Майор', value='Майор'),
    app_commands.Choice(name='Подполковник', value='Подполковник'),
    app_commands.Choice(name='Полковник', value='Полковник'),
])
async def promote_member_slash(interaction: discord.Interaction, member: discord.Member, rank: app_commands.Choice[str]):
    # Проверка прав (Админ, Управление ролями или Военкомат)
    has_role = isinstance(interaction.user, discord.Member) and XP_ADMIN_ROLE_ID in [r.id for r in interaction.user.roles]
    if not interaction.user.guild_permissions.administrator and not interaction.user.guild_permissions.manage_roles and not has_role:
        await interaction.response.send_message("❌ У вас нет прав для повышения участников!", ephemeral=True)
        return

    rank_name = rank.value
    rank_info = RANKS_DATA.get(rank_name)
    
    if not rank_info:
        await interaction.response.send_message("❌ Ошибка: Данные о звании не найдены.", ephemeral=True)
        return

    await interaction.response.defer()
    
    try:
        # Список ролей для удаления (все звания и категории)
        roles_to_remove = []
        for r_id in ALL_RANK_ROLES + ALL_CATEGORY_ROLES:
            role = interaction.guild.get_role(r_id)
            if role and role in member.roles:
                roles_to_remove.append(role)
        
        # Удаляем старые роли
        if roles_to_remove:
            await member.remove_roles(*roles_to_remove)
            
        # Добавляем новые роли
        new_rank_role = interaction.guild.get_role(rank_info['role'])
        new_cat_role = interaction.guild.get_role(rank_info['cat'])
        
        roles_to_add = []
        if new_rank_role: roles_to_add.append(new_rank_role)
        if new_cat_role: roles_to_add.append(new_cat_role)
        
        if roles_to_add:
            await member.add_roles(*roles_to_add)
            
        embed = discord.Embed(
            title="📈 Повышение в звании",
            description=f"Участник {member.mention} был повышен до звания **{rank_name}**!",
            color=0x00ff00,
            timestamp=discord.utils.utcnow()
        )
        embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else None)
        embed.add_field(name="🎖️ Новое звание", value=rank_name, inline=True)
        embed.set_footer(text=f"Исполнил: {interaction.user.display_name}")
        
        await interaction.followup.send(embed=embed)
        
    except discord.Forbidden:
        await interaction.followup.send("❌ Ошибка: У бота нет прав для управления ролями этого участника. Проверьте иерархию ролей!")
    except Exception as e:
        await interaction.followup.send(f"❌ Произошла ошибка: {e}")


@bot.tree.command(name='пред', description='Выдать устное предупреждение')
@app_commands.describe(member='Участник', reason='Причина предупреждения')
async def warn_member(interaction: discord.Interaction, member: discord.Member, reason: str):
    # Проверка прав (Админ или РУВП)
    has_role = isinstance(interaction.user, discord.Member) and RUVP_ROLE_ID in [r.id for r in interaction.user.roles]
    if not interaction.user.guild_permissions.administrator and not has_role:
        await interaction.response.send_message("❌ У вас нет прав для выдачи предупреждений (требуется роль РУВП)!", ephemeral=True)
        return

    embed = discord.Embed(
        title="⚠️ Предупреждение (Пред)",
        description=f"Участнику {member.mention} было выдано устное предупреждение.",
        color=0xf1c40f,
        timestamp=discord.utils.utcnow()
    )
    embed.add_field(name="📝 Причина", value=reason, inline=False)
    embed.add_field(name="👤 Выдал", value=interaction.user.mention, inline=True)
    embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else None)
    
    await interaction.response.send_message(embed=embed)
    
    # Логирование в БД
    log_reprimand(member.id, "Предупреждение (Пред)", reason, interaction.user.id)

    # Логирование в спец. канал (Текстовый формат по просьбе пользователя)
    log_channel = bot.get_channel(1470624863969476638)
    if log_channel:
        await log_channel.send(f"{member.mention} было выдано предупреждение {interaction.user.mention} по причине:\n{reason}")


@bot.tree.command(name='выговор', description='Выдать официальный выговор')
@app_commands.describe(member='Участник', vygovore_type='Тип выговора', reason='Причина')
@app_commands.choices(vygovore_type=[
    app_commands.Choice(name='Выговор [1/3]', value='Выговор [1/3]'),
    app_commands.Choice(name='Выговор [2/3]', value='Выговор [2/3]'),
    app_commands.Choice(name='Выговор [3/3]', value='Выговор [3/3]'),
    app_commands.Choice(name='Строгий Выговор [1/2]', value='Строгий Выговор [1/2]'),
    app_commands.Choice(name='Строгий Выговор [2/2]', value='Строгий Выговор [2/2]'),
])
async def reprimand_member(interaction: discord.Interaction, member: discord.Member, vygovore_type: app_commands.Choice[str], reason: str):
    # Проверка прав (Админ или РУВП)
    has_role = isinstance(interaction.user, discord.Member) and RUVP_ROLE_ID in [r.id for r in interaction.user.roles]
    if not interaction.user.guild_permissions.administrator and not has_role:
        await interaction.response.send_message("❌ У вас нет прав для выдачи выговоров (требуется роль РУВП)!", ephemeral=True)
        return

    await interaction.response.defer()
    
    try:
        # Список ролей для удаления (все виды выговоров)
        roles_to_remove = []
        for r_id in VYGOVOR_ROLES.values():
            role = interaction.guild.get_role(r_id)
            if role and role in member.roles:
                roles_to_remove.append(role)
        
        if roles_to_remove:
            await member.remove_roles(*roles_to_remove)
            
        # Добавляем новый выговор и хедер
        new_role_id = VYGOVOR_ROLES[vygovore_type.value]
        new_role = interaction.guild.get_role(new_role_id)
        header_role = interaction.guild.get_role(VYGOVOR_HEADER_ID)
        
        roles_to_add = []
        if new_role: roles_to_add.append(new_role)
        if header_role and header_role not in member.roles: roles_to_add.append(header_role)
        
        if roles_to_add:
            await member.add_roles(*roles_to_add)
            
        embed = discord.Embed(
            title="🛑 Официальный выговор",
            description=f"Участнику {member.mention} был вынесен дисциплинарный выговор.",
            color=0xe74c3c,
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="📌 Тип", value=vygovore_type.value, inline=True)
        embed.add_field(name="📝 Причина", value=reason, inline=False)
        embed.add_field(name="👤 Выдал", value=interaction.user.mention, inline=True)
        embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else None)
        
        await interaction.followup.send(embed=embed)

        # Логирование в БД
        log_reprimand(member.id, vygovore_type.value, reason, interaction.user.id)

        # Логирование в спец. канал (Текстовый формат по просьбе пользователя)
        log_channel = bot.get_channel(1470624863969476638)
        if log_channel:
            await log_channel.send(f"{member.mention} был выдан \"{vygovore_type.value}\" {interaction.user.mention} по причине:\n{reason}")
        
    except discord.Forbidden:
        await interaction.followup.send("❌ Ошибка: У бота нет прав на управление ролями этого участника.")
    except Exception as e:
        await interaction.followup.send(f"❌ Произошла ошибка: {e}")


bot.tree.add_command(xp_group)


# ═══════════════════════════════════════════
#  Управление XP (Панель)
# ═══════════════════════════════════════════

class XPAmountModal(ui.Modal, title='Выдача опыта'):
    amount = ui.TextInput(label='Количество XP', placeholder='Например: 50', min_length=1, max_length=6)
    reason = ui.TextInput(label='Причина', style=discord.TextStyle.paragraph, placeholder='Участие в тренировке / боевые заслуги', required=True)

    def __init__(self, targets):
        super().__init__()
        self.targets = targets # Список участников

    async def on_submit(self, interaction: discord.Interaction):
        try:
            val = int(self.amount.value)
            if val <= 0: raise ValueError
        except ValueError:
            await interaction.response.send_message("❌ Введите корректное положительное число!", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        
        for member in self.targets:
            if not member.bot:
                add_xp(member.id, val)
                log_xp_action(member.id, val, self.reason.value, interaction.user.id, 'give')
        
        await update_xp_leaderboard()
        
        count = len(self.targets)
        target_desc = f"**{count}** участников" if count > 1 else self.targets[0].mention
        
        embed = discord.Embed(
            title="✅ Опыт начислен",
            description=f"Выдано **{val} XP** для {target_desc}.\n**Причина:** {self.reason.value}",
            color=0x2ecc71
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        
        # Лог в канал
        log_channel = interaction.guild.get_channel(1491008043616440390)
        if log_channel:
            log_embed = discord.Embed(
                title="💰 Массовая выдача XP" if count > 1 else "💰 Выдача XP",
                description=f"Администратор {interaction.user.mention} выдал **{val} XP** для {target_desc}.",
                color=0xf1c40f,
                timestamp=discord.utils.utcnow()
            )
            log_embed.add_field(name="📝 Причина", value=self.reason.value)
            await log_channel.send(embed=log_embed)

class XPManagementView(ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @ui.button(label='👤 Лично', style=discord.ButtonStyle.primary, emoji="🎖️")
    async def individual(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="Выберите бойца для награждения:", view=XPUserSelectView(), embed=None)

    @ui.button(label='🔊 Всем в моем ГЧ', style=discord.ButtonStyle.success, emoji="🎙️")
    async def voice_xp(self, interaction: discord.Interaction, button: ui.Button):
        if not interaction.user.voice or not interaction.user.voice.channel:
            await interaction.response.send_message("❌ Вы должны находиться в голосовом канале!", ephemeral=True)
            return
            
        members = [m for m in interaction.user.voice.channel.members if not m.bot]
        if not members:
            await interaction.response.send_message("❌ В канале никого нет (кроме ботов)!", ephemeral=True)
            return
            
        await interaction.response.send_modal(XPAmountModal(members))

    @ui.button(label='👥 По роли', style=discord.ButtonStyle.secondary, emoji="🛡️")
    async def role_xp(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="Выберите роль, участникам которой выдать опыт:", view=XPRoleSelectView(), embed=None)

class XPUserSelectView(ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @ui.select(cls=ui.UserSelect, placeholder="Выберите бойца...")
    async def select_user(self, interaction: discord.Interaction, select: ui.UserSelect):
        member = select.values[0]
        await interaction.response.send_modal(XPAmountModal([member]))

class XPRoleSelectView(ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @ui.select(cls=ui.RoleSelect, placeholder="Выберите роль...")
    async def select_role(self, interaction: discord.Interaction, select: ui.RoleSelect):
        role = select.values[0]
        members = [m for m in role.members if not m.bot]
        if not members:
            await interaction.response.send_message(f"❌ В роли {role.mention} нет участников!", ephemeral=True)
            return
            
        await interaction.response.send_modal(XPAmountModal(members))

# ═══════════════════════════════════════════
#  Панель управления (Админ-центр)
# ═══════════════════════════════════════════

class AdminControlPanel(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label='📢 Объявление', style=discord.ButtonStyle.primary, custom_id='admin_broadcast')
    async def broadcast(self, interaction: discord.Interaction, button: ui.Button):
        # Отправляем модалку мгновенно, проверку прав сделаем в on_submit самого модального окна
        await interaction.response.send_modal(BroadcastModal())

    @ui.button(label='🛑 Дисциплина', style=discord.ButtonStyle.danger, custom_id='admin_vygovore_btn')
    async def vygovore_btn(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [RUVP_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав (требуется роль РУВП)!", ephemeral=True)
            return
        
        embed = discord.Embed(
            title="🛑 Дисциплинарный Отдел",
            description=(
                "Вы перешли в раздел управления дисциплиной.\n\n"
                "**Инструкция:**\n"
                "1️⃣ Выберите нарушителя из списка ниже.\n"
                "2️⃣ Выберите действие (снять один или все выговоры).\n\n"
                "*Все действия логируются в системе мониторинга.*"
            ),
            color=0xe74c3c
        )
        embed.set_footer(text="Система Дисциплинарного Контроля")
        await interaction.response.send_message(embed=embed, view=VygovoreManagementView(), ephemeral=True)

    @ui.button(label='🎖️ Управление составом', style=discord.ButtonStyle.success, custom_id='admin_ranks_btn')
    async def ranks_btn(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [XP_ADMIN_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав (требуется роль Военкомат)!", ephemeral=True)
            return
            
        embed = discord.Embed(
            title="🎖️ Управление Составом",
            description=(
                "Вы перешли в раздел управления персоналом.\n\n"
                "**Доступные действия:**\n"
                "• Принятие на службу (выдача начального пакета ролей).\n"
                "• Повышение в звании (через команду `/повысить`).\n\n"
                "Выберите бойца для начала работы:"
            ),
            color=0x2ecc71
        )
        embed.set_footer(text="Военкомат | Управление Кадрами")
        await interaction.response.send_message(embed=embed, view=RankManagementView(), ephemeral=True)

    @ui.button(label='🚨 Сирена', style=discord.ButtonStyle.danger, custom_id='admin_siren')
    async def siren_btn(self, interaction: discord.Interaction, button: ui.Button):
        await self._play_asset(interaction, "https://www.myinstants.com/media/sounds/air-raid-siren.mp3")

    @ui.button(label='🫡 Гимн', style=discord.ButtonStyle.success, custom_id='admin_anthem')
    async def anthem_btn(self, interaction: discord.Interaction, button: ui.Button):
        await self._play_asset(interaction, "https://www.youtube.com/watch?v=U06jlgpMtQs")

    async def _play_asset(self, interaction, url):
        if not interaction.user.voice:
            await interaction.response.send_message("❌ Вы должны быть в ГЧ!", ephemeral=True)
            return
        
        await interaction.response.defer(ephemeral=True)
        
        channel = interaction.user.voice.channel
        voice_client = interaction.guild.voice_client
        
        try:
            if voice_client is None or not voice_client.is_connected():
                voice_client = await channel.connect()
                await asyncio.sleep(0.5) # Даем время на установку соединения
            elif voice_client.channel != channel:
                await voice_client.move_to(channel)
                await asyncio.sleep(0.5)

            player = await YTDLSource.from_url(url, loop=bot.loop, stream=True)
            
            if voice_client.is_playing():
                voice_client.stop()
                
            voice_client.play(player)
            await interaction.followup.send(f"✅ Включено: **{player.title}**", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка: {e}", ephemeral=True)

    @ui.button(label='📊 Аналитика', style=discord.ButtonStyle.secondary, custom_id='admin_analytics')
    async def analytics_btn(self, interaction: discord.Interaction, button: ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return
            
        await interaction.response.defer(ephemeral=True)
        
        try:
            # 1. Сбор данных по званиям
            rank_counts = {}
            for r_name, data in RANKS_DATA.items():
                role = interaction.guild.get_role(data['role'])
                if role:
                    count = len(role.members)
                    if count > 0:
                        rank_counts[r_name] = count
            
            # 2. Сбор данных из БД
            conn = sqlite3.connect('army.db')
            cursor = conn.cursor()
            
            # Общий опыт
            cursor.execute("SELECT SUM(xp) FROM xp")
            total_xp = cursor.fetchone()[0] or 0
            
            # Топ активных (по опыту)
            cursor.execute("SELECT user_id, xp FROM xp ORDER BY xp DESC LIMIT 3")
            top_users = cursor.fetchall()
            
            conn.close()
            
            # 3. Генерация графика (Pie Chart)
            plt.style.use('dark_background')
            fig, ax = plt.subplots(figsize=(8, 6))
            
            labels = list(rank_counts.keys())
            sizes = list(rank_counts.values())
            colors = plt.cm.Paired(np.linspace(0, 1, len(labels)))
            
            ax.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=140, colors=colors, textprops={'fontsize': 12})
            ax.set_title("Распределение личного состава по званиям", fontsize=16, pad=20)
            
            # Сохранение графика в буфер
            buf = io.BytesIO()
            plt.savefig(buf, format='png', bbox_inches='tight')
            buf.seek(0)
            plt.close(fig)
            
            # 4. Формирование Embed
            embed = discord.Embed(
                title="📊 Интеллектуальный Аналитик: Штабной отчет",
                description="Текущая сводка состояния личного состава и достижений.",
                color=0x3498db,
                timestamp=discord.utils.utcnow()
            )
            
            embed.add_field(name="👥 Численность", value=f"**{sum(sizes)}** чел.", inline=True)
            embed.add_field(name="💰 Общий опыт", value=f"**{total_xp} XP**", inline=True)
            
            top_text = ""
            for i, (uid, u_xp) in enumerate(top_users, 1):
                member = interaction.guild.get_member(uid)
                name = member.display_name if member else f"ID: {uid}"
                top_text += f"{i}. {name} — `{u_xp} XP`\n"
            
            embed.add_field(name="🎖️ Самые активные", value=top_text or "Данных нет", inline=False)
            
            file = discord.File(buf, filename="analytics.png")
            embed.set_image(url="attachment://analytics.png")
            
            await interaction.followup.send(file=file, embed=embed, ephemeral=True)
            
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка аналитики: {e}", ephemeral=True)

    @ui.button(label='💰 Опыт', style=discord.ButtonStyle.secondary, custom_id='admin_xp_btn')
    async def xp_btn(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [XP_ADMIN_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав (требуется роль Военкомат/Админ)!", ephemeral=True)
            return
            
        embed = discord.Embed(
            title="💰 Управление Опытом (XP)",
            description=(
                "Выберите способ начисления опыта:\n\n"
                "👤 **Лично:** Выдать конкретному бойцу.\n"
                "🔊 **Голосовой канал:** Выдать всем, кто сейчас с вами в ГЧ (для тренировок).\n"
                "👥 **По роли:** Выдать всем участникам определенной роли."
            ),
            color=0xf1c40f
        )
        await interaction.response.send_message(embed=embed, view=XPManagementView(), ephemeral=True)

        await interaction.response.send_message(embed=embed, view=XPManagementView(), ephemeral=True)

class VygovoreManagementView(ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.selected_member = None

    @ui.select(cls=ui.UserSelect, placeholder='Выберите бойца...', custom_id='vyg_user_select')
    async def select_user(self, interaction: discord.Interaction, select: ui.UserSelect):
        self.selected_member = select.values[0]
        
        # Получаем активные выговоры участника
        active_reprimands = []
        for name, r_id in VYGOVOR_ROLES.items():
            if any(r.id == r_id for r in self.selected_member.roles):
                active_reprimands.append(name)
        
        reprimands_text = "\n".join([f"• {r}" for r in active_reprimands]) if active_reprimands else "Отсутствуют"
        
        # Получаем историю из БД
        history = get_reprimand_history(self.selected_member.id)
        history_text = ""
        if history:
            for rep_type, reason, given_by, ts in history:
                admin = interaction.guild.get_member(given_by)
                admin_name = admin.display_name if admin else f"ID: {given_by}"
                # Форматируем дату
                date_str = ts.split()[0] if ' ' in ts else ts
                history_text += f"📅 `{date_str}` | **{rep_type}**\n└ *Причина:* {reason}\n"
        else:
            history_text = "*История наказаний чиста*"

        embed = discord.Embed(
            title=f"🛑 Дисциплинарное дело: {self.selected_member.display_name}",
            description=(
                f"**Текущие взыскания:**\n{reprimands_text}\n\n"
                f"**📜 История наказаний:**\n{history_text}\n"
                "Выберите действие ниже:"
            ),
            color=0xe74c3c
        )
        embed.set_thumbnail(url=self.selected_member.display_avatar.url)
        
        await interaction.response.edit_message(embed=embed, view=VygovoreActionView(self.selected_member))

class VygovoreActionView(ui.View):
    def __init__(self, member):
        super().__init__(timeout=60)
        self.member = member

    @ui.button(label='Выдать выговор', style=discord.ButtonStyle.danger, emoji="🛑")
    async def give_reprimand(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message(f"Выберите тип выговора для {self.member.mention}:", view=VygovoreGiveSelectView(self.member), ephemeral=True)

    @ui.button(label='Выдать пред', style=discord.ButtonStyle.secondary, emoji="⚠️")
    async def give_warning(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(VygovoreWarnModal(self.member))

    @ui.button(label='Снять определенный', style=discord.ButtonStyle.primary, emoji="📋")
    async def remove_specific(self, interaction: discord.Interaction, button: ui.Button):
        options = []
        for name, r_id in VYGOVOR_ROLES.items():
            if any(r.id == r_id for r in self.member.roles):
                options.append(discord.SelectOption(label=name, value=str(r_id), emoji="➖"))
        
        if not options:
            await interaction.response.send_message("❌ У участника нет активных выговоров.", ephemeral=True)
            return
            
        embed = discord.Embed(
            title="➖ Снятие взыскания",
            description=f"Выберите конкретный выговор для снятия с {self.member.mention}:",
            color=0x3498db
        )
        view = VygovoreRemoveSelectView(self.member, options)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @ui.button(label='Снять ВСЕ', style=discord.ButtonStyle.success, emoji="✅")
    async def remove_all(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.defer(ephemeral=True)
        roles_to_remove = []
        for r_id in list(VYGOVOR_ROLES.values()) + [VYGOVOR_HEADER_ID]:
            role = interaction.guild.get_role(r_id)
            if role and role in self.member.roles:
                roles_to_remove.append(role)
        
        if roles_to_remove:
            await self.member.remove_roles(*roles_to_remove)
            
            embed = discord.Embed(
                title="✅ Дисциплинарная амнистия",
                description=f"С участника {self.member.mention} успешно сняты **все** взыскания.",
                color=0x2ecc71
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            
            # Лог
            log_channel = interaction.guild.get_channel(1470624863969476638)
            if log_channel:
                log_embed = discord.Embed(
                    title="📝 Лог: Полная очистка",
                    description=f"Администратор {interaction.user.mention} снял все выговоры с {self.member.mention}.",
                    color=0x2ecc71,
                    timestamp=discord.utils.utcnow()
                )
                await log_channel.send(embed=log_embed)
        else:
            await interaction.followup.send("❌ У участника нет активных выговоров.", ephemeral=True)


class VygovoreWarnModal(ui.Modal, title='Выдача предупреждения'):
    reason = ui.TextInput(label='Причина', style=discord.TextStyle.paragraph, placeholder='Нарушение устава / субординации', required=True)

    def __init__(self, member):
        super().__init__()
        self.member = member

    async def on_submit(self, interaction: discord.Interaction):
        # Логика выдачи преда (копия /пред)
        embed = discord.Embed(
            title="⚠️ Предупреждение (Пред)",
            description=f"Участнику {self.member.mention} было выдано устное предупреждение.",
            color=0xf1c40f,
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="📝 Причина", value=self.reason.value, inline=False)
        embed.add_field(name="👤 Выдал", value=interaction.user.mention, inline=True)
        embed.set_thumbnail(url=self.member.display_avatar.url if self.member.display_avatar else None)
        
        await interaction.response.send_message(embed=embed)
        
        log_reprimand(self.member.id, "Предупреждение (Пред)", self.reason.value, interaction.user.id)
        
        # Логирование в спец. канал (Текстовый формат по просьбе пользователя)
        log_channel = interaction.guild.get_channel(1470624863969476638)
        if log_channel:
            await log_channel.send(f"{self.member.mention} было выдано предупреждение {interaction.user.mention} по причине:\n{self.reason.value}")


class VygovoreGiveSelectView(ui.View):
    def __init__(self, member):
        super().__init__(timeout=60)
        self.member = member
        options = []
        for name in VYGOVOR_ROLES.keys():
            options.append(discord.SelectOption(label=name, emoji="🛑"))
        self.add_item(VygovoreGiveSelect(member, options))

class VygovoreGiveSelect(ui.Select):
    def __init__(self, member, options):
        super().__init__(placeholder="Выберите тип выговора...", options=options)
        self.member = member

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(VygovoreGiveModal(self.member, self.values[0]))

class VygovoreGiveModal(ui.Modal, title='Выдача выговора'):
    reason = ui.TextInput(label='Причина', style=discord.TextStyle.paragraph, required=True)

    def __init__(self, member, v_type):
        super().__init__()
        self.member = member
        self.v_type = v_type

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            # Снимаем старые выговоры
            roles_to_remove = []
            for r_id in VYGOVOR_ROLES.values():
                role = interaction.guild.get_role(r_id)
                if role and role in self.member.roles:
                    roles_to_remove.append(role)
            if roles_to_remove: await self.member.remove_roles(*roles_to_remove)

            # Выдаем новый
            new_role_id = VYGOVOR_ROLES[self.v_type]
            new_role = interaction.guild.get_role(new_role_id)
            header_role = interaction.guild.get_role(VYGOVOR_HEADER_ID)
            
            roles_to_add = []
            if new_role: roles_to_add.append(new_role)
            if header_role and header_role not in self.member.roles: roles_to_add.append(header_role)
            
            if roles_to_add: await self.member.add_roles(*roles_to_add)

            embed = discord.Embed(
                title="🛑 Официальный выговор",
                description=f"Участнику {self.member.mention} был вынесен дисциплинарный выговор.",
                color=0xe74c3c,
                timestamp=discord.utils.utcnow()
            )
            embed.add_field(name="📌 Тип", value=self.v_type, inline=True)
            embed.add_field(name="📝 Причина", value=self.reason.value, inline=False)
            embed.add_field(name="👤 Выдал", value=interaction.user.mention, inline=True)
            embed.set_thumbnail(url=self.member.display_avatar.url)
            
            await interaction.followup.send(embed=embed)
            log_reprimand(self.member.id, self.v_type, self.reason.value, interaction.user.id)
            
            # Логирование в спец. канал (Текстовый формат по просьбе пользователя)
            log_channel = interaction.guild.get_channel(1470624863969476638)
            if log_channel:
                await log_channel.send(f"{self.member.mention} был выдан \"{self.v_type}\" {interaction.user.mention} по причине:\n{self.reason.value}")
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка: {e}", ephemeral=True)

class VygovoreRemoveSelectView(ui.View):
    def __init__(self, member, options):
        super().__init__(timeout=60)
        self.member = member
        self.add_item(VygovoreRemoveSelect(member, options))

class VygovoreRemoveSelect(ui.Select):
    def __init__(self, member, options):
        super().__init__(placeholder="Выберите выговор для удаления...", options=options)
        self.member = member

    async def callback(self, interaction: discord.Interaction):
        role_id = int(self.values[0])
        role = interaction.guild.get_role(role_id)
        if role:
            await self.member.remove_roles(role)
            
            # Если выговоров больше нет, снимаем и хедер
            remaining = False
            for r_id in VYGOVOR_ROLES.values():
                if any(r.id == r_id for r in self.member.roles):
                    remaining = True
                    break
            
            if not remaining:
                header_role = interaction.guild.get_role(VYGOVOR_HEADER_ID)
                if header_role and header_role in self.member.roles:
                    await self.member.remove_roles(header_role)

            embed = discord.Embed(
                title="✅ Выговор снят",
                description=f"Взыскание `{role.name}` успешно снято с {self.member.mention}.",
                color=0x2ecc71
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
            # Лог
            log_channel = interaction.guild.get_channel(1470624863969476638)
            if log_channel:
                log_embed = discord.Embed(
                    title="📝 Лог: Снятие выговора",
                    description=f"Администратор {interaction.user.mention} снял выговор `{role.name}` с {self.member.mention}.",
                    color=0x3498db,
                    timestamp=discord.utils.utcnow()
                )
                await log_channel.send(embed=log_embed)
        else:
            await interaction.response.send_message("❌ Роль не найдена.", ephemeral=True)

class RankManagementView(ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.selected_member = None

    @ui.button(label='🔒 Набор в ССО (Вкл/Выкл)', style=discord.ButtonStyle.secondary, row=0)
    async def sso_toggle(self, interaction: discord.Interaction, button: ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return
        with sqlite3.connect('army.db') as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM counters WHERE name = 'sso_locked'")
            is_locked = cursor.fetchone()[0]
            new_state = 1 if is_locked == 0 else 0
            cursor.execute("UPDATE counters SET value = ? WHERE name = 'sso_locked'", (new_state,))
            conn.commit()
        status = "ЗАКРЫТ 🔒" if new_state == 1 else "ОТКРЫТ ✅"
        await interaction.response.send_message(f"Набор в ССО теперь **{status}**", ephemeral=True)
        await setup_sso_panel()

    @ui.select(cls=ui.UserSelect, placeholder='Выберите бойца для управления...', custom_id='rank_user_select', row=1)
    async def select_user(self, interaction: discord.Interaction, select: ui.UserSelect):
        self.selected_member = select.values[0]
        # Определяем текущее звание
        current_rank = "Рядовой"
        for r_name, data in RANKS_DATA.items():
            if any(r.id == data['role'] for r in self.selected_member.roles):
                current_rank = r_name
                break

        embed = discord.Embed(
            title=f"👤 Управление бойцом: {self.selected_member.display_name}",
            description=f"**Текущее звание:** {current_rank}\n\nВыберите необходимое действие в меню ниже:",
            color=0x2ecc71
        )
        embed.set_thumbnail(url=self.selected_member.display_avatar.url)
        view = RankActionView(self.selected_member)
        await interaction.response.edit_message(embed=embed, view=view)

class RankSelectView(ui.View):
    def __init__(self, member):
        super().__init__(timeout=60)
        self.member = member
        
        options = []
        for rank_name in RANKS_DATA.keys():
            options.append(discord.SelectOption(label=rank_name, value=rank_name, emoji="🎖️"))
        
        self.add_item(RankSelect(member, options))

class RankSelect(ui.Select):
    def __init__(self, member, options):
        super().__init__(placeholder="Выберите новое звание...", options=options)
        self.member = member

    async def callback(self, interaction: discord.Interaction):
        rank_name = self.values[0]
        rank_info = RANKS_DATA.get(rank_name)
        
        await interaction.response.defer(ephemeral=True)
        
        try:
            # Список ролей для удаления (все звания и категории)
            roles_to_remove = []
            for r_id in ALL_RANK_ROLES + ALL_CATEGORY_ROLES:
                role = interaction.guild.get_role(r_id)
                if role and role in self.member.roles:
                    roles_to_remove.append(role)
            
            # Удаляем старые роли
            if roles_to_remove:
                await self.member.remove_roles(*roles_to_remove)
                
            # Добавляем новые роли
            new_rank_role = interaction.guild.get_role(rank_info['role'])
            new_cat_role = interaction.guild.get_role(rank_info['cat'])
            
            roles_to_add = []
            if new_rank_role: roles_to_add.append(new_rank_role)
            if new_cat_role: roles_to_add.append(new_cat_role)
            
            if roles_to_add:
                await self.member.add_roles(*roles_to_add)
                
            embed = discord.Embed(
                title="📈 Повышение (через Панель)",
                description=f"Участник {self.member.mention} был повышен до звания **{rank_name}**!",
                color=0x2ecc71,
                timestamp=discord.utils.utcnow()
            )
            embed.set_thumbnail(url=self.member.display_avatar.url if self.member.display_avatar else None)
            embed.add_field(name="🎖️ Новое звание", value=rank_name, inline=True)
            embed.set_footer(text=f"Администратор: {interaction.user.display_name}")
            
            await interaction.followup.send(embed=embed)
            
        except discord.Forbidden:
            await interaction.followup.send("❌ Ошибка: У бота нет прав для управления ролями этого участника.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Произошла ошибка: {e}", ephemeral=True)

class RankActionView(ui.View):
    def __init__(self, member):
        super().__init__(timeout=60)
        self.member = member

    @ui.button(label='Повысить', style=discord.ButtonStyle.success, emoji="📈")
    async def promote(self, interaction: discord.Interaction, button: ui.Button):
        # Автоматическое определение следующего звания
        RANKS_ORDER = [
            'Рекрут', 'Солдат', 'Старший солдат', 'Сержант', 'Штаб сержант', 
            'Лейтенант', 'Старший Лейтенант', 'Капитан', 'Майор', 'Подполковник', 'Полковник'
        ]
        current_rank_idx = -1
        for idx, r_name in enumerate(RANKS_ORDER):
            role_id = RANKS_DATA[r_name]['role']
            if any(r.id == role_id for r in self.member.roles):
                current_rank_idx = idx
                break
        
        if current_rank_idx == len(RANKS_ORDER) - 1:
            await interaction.response.send_message("❌ Боец уже имеет максимальное звание!", ephemeral=True)
            return

        next_rank = RANKS_ORDER[current_rank_idx + 1]
        view = RankConfirmationView(self.member, next_rank, "повышение")
        await interaction.response.send_message(f"Вы уверены, что хотите повысить {self.member.mention} до **{next_rank}**?", view=view, ephemeral=True)

    @ui.button(label='Понизить', style=discord.ButtonStyle.danger, emoji="📉")
    async def demote(self, interaction: discord.Interaction, button: ui.Button):
        RANKS_ORDER = [
            'Рекрут', 'Солдат', 'Старший солдат', 'Сержант', 'Штаб сержант', 
            'Лейтенант', 'Старший Лейтенант', 'Капитан', 'Майор', 'Подполковник', 'Полковник'
        ]
        current_rank_idx = -1
        for idx, r_name in enumerate(RANKS_ORDER):
            role_id = RANKS_DATA[r_name]['role']
            if any(r.id == role_id for r in self.member.roles):
                current_rank_idx = idx
                break
        
        if current_rank_idx <= 0:
            await interaction.response.send_message("❌ Некуда понижать!", ephemeral=True)
            return

        prev_rank = RANKS_ORDER[current_rank_idx - 1]
        view = RankConfirmationView(self.member, prev_rank, "понижение")
        await interaction.response.send_message(f"Вы уверены, что хотите понизить {self.member.mention} до **{prev_rank}**?", view=view, ephemeral=True)

    @ui.button(label='Принять', style=discord.ButtonStyle.primary, emoji="✅")
    async def accept(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.defer(ephemeral=True)
        await process_accept_logic(interaction, self.member)
        await interaction.followup.send(f"✅ {self.member.mention} принят на службу!", ephemeral=True)

    @ui.button(label='Активность', style=discord.ButtonStyle.secondary, emoji="📊")
    async def activity(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.defer(ephemeral=True)
        xp = get_xp(self.member.id)
        voice_seconds = get_voice_time(self.member.id)
        
        # Форматирование времени в голосе
        hours = voice_seconds // 3600
        minutes = (voice_seconds % 3600) // 60
        voice_str = f"**{hours}ч. {minutes}мин.**" if hours > 0 or minutes > 0 else "*Менее минуты*"
        
        # Получаем историю XP (подробную с временем)
        xp_history = get_xp_history(self.member.id, limit=8)
        xp_text = ""
        for amount, reason, given_by, action, ts in xp_history:
            icon = "➕" if action == "give" else "➖"
            # ts в формате YYYY-MM-DD HH:MM:SS. Извлекаем HH:MM:SS
            time_str = ts.split()[1] if ' ' in ts else ts
            date_str = ts.split()[0] if ' ' in ts else ts
            xp_text += f"`{date_str}` **{time_str}** | {icon} **{amount}**\n└ *{reason}*\n"
        
        # Получаем историю выговоров
        rep_history = get_reprimand_history(self.member.id, limit=5)
        rep_text = ""
        for r_type, reason, given_by, ts in rep_history:
            date_str = ts.split()[0] if ' ' in ts else ts
            rep_text += f"`{date_str}` | 🛑 **{r_type}**\n└ *{reason}*\n"

        # Дополнительная информация о стаже
        joined_days = (discord.utils.utcnow() - self.member.joined_at).days
        
        embed = discord.Embed(
            title=f"📁 Досье Активности: {self.member.display_name}",
            description=f"Подробный отчет о службе военнослужащего.",
            color=0x2f3136,
            timestamp=discord.utils.utcnow()
        )
        embed.set_thumbnail(url=self.member.display_avatar.url)
        
        # Основные показатели
        embed.add_field(name="💰 Общий Опыт", value=f"```fix\n{xp} XP\n```", inline=True)
        embed.add_field(name="🎙️ В Голосе", value=f"```yaml\n{voice_str}\n```", inline=True)
        embed.add_field(name="🎖️ Стаж Службы", value=f"```\n{joined_days} дн.\n```", inline=True)
        
        # Даты
        embed.add_field(name="📅 Прибыл в часть", value=f"<t:{int(self.member.joined_at.timestamp())}:D> (<t:{int(self.member.joined_at.timestamp())}:R>)", inline=False)
        
        # История изменений (XP)
        embed.add_field(name="📈 Лог изменений Опыта (последние 8)", value=xp_text or "*История пуста*", inline=False)
        
        # История взысканий
        embed.add_field(name="🛑 Дисциплинарная история", value=rep_text or "*Чисто*", inline=False)
        
        embed.set_footer(text="Центр Управления Информацией | Армия", icon_url=interaction.guild.icon.url if interaction.guild.icon else None)
        
        await interaction.followup.send(embed=embed, ephemeral=True)


class RankConfirmationView(ui.View):
    def __init__(self, member, rank_name, action_type):
        super().__init__(timeout=60)
        self.member = member
        self.rank_name = rank_name
        self.action_type = action_type

    @ui.button(label='Подтвердить', style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        rank_info = RANKS_DATA.get(self.rank_name)
        await interaction.response.defer(ephemeral=True)
        try:
            # Снимаем старые звания
            roles_to_remove = []
            for r_id in ALL_RANK_ROLES + ALL_CATEGORY_ROLES:
                role = interaction.guild.get_role(r_id)
                if role and role in self.member.roles: roles_to_remove.append(role)
            if roles_to_remove: await self.member.remove_roles(*roles_to_remove)
            
            # Выдаем новые
            new_rank_role = interaction.guild.get_role(rank_info['role'])
            new_cat_role = interaction.guild.get_role(rank_info['cat'])
            roles_to_add = []
            if new_rank_role: roles_to_add.append(new_rank_role)
            if new_cat_role: roles_to_add.append(new_cat_role)
            if roles_to_add: await self.member.add_roles(*roles_to_add)

            title = "📈 Повышение" if self.action_type == "повышение" else "📉 Понижение"
            color = 0x2ecc71 if self.action_type == "повышение" else 0xe74c3c
            
            embed = discord.Embed(title=f"{title} (через Панель)", description=f"Участник {self.member.mention} был **{self.action_type}** до звания **{self.rank_name}**!", color=color)
            embed.set_thumbnail(url=self.member.display_avatar.url)
            embed.set_footer(text=f"Администратор: {interaction.user.display_name}")
            await interaction.followup.send(embed=embed)
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка: {e}", ephemeral=True)

    @ui.button(label='Отмена', style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="❌ Действие отменено.", view=None)


class BroadcastModal(ui.Modal, title='Создание объявления'):
    message_text = ui.TextInput(
        label='Текст сообщения',
        style=discord.TextStyle.paragraph,
        placeholder='Введите текст, который будет отправлен всем участникам...',
        required=True,
        max_length=2000
    )

    async def on_submit(self, interaction: discord.Interaction):
        # Проверка прав (Админ или специальные роли)
        has_role = any(r.id in [XP_ADMIN_ROLE_ID, RUVP_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return

        # Переходим к выбору аудитории
        view = BroadcastAudienceView(self.message_text.value)
        embed = discord.Embed(
            title='👥 Выбор аудитории',
            description='Кому вы хотите отправить это сообщение?',
            color=0x3498db
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class BroadcastAudienceView(ui.View):
    def __init__(self, text):
        super().__init__(timeout=60)
        self.text = text

    @ui.button(label='Всеобщее', style=discord.ButtonStyle.primary, emoji="📢")
    async def all_server(self, interaction: discord.Interaction, button: ui.Button):
        await self._go_to_photo(interaction, interaction.guild.members)

    @ui.button(label='По роли', style=discord.ButtonStyle.secondary, emoji="👥")
    async def by_role(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="Выберите роль для рассылки:", view=BroadcastRoleSelectView(self.text), embed=None)

    @ui.button(label='Личное', style=discord.ButtonStyle.secondary, emoji="👤")
    async def personal(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="Выберите пользователя для сообщения:", view=BroadcastUserSelectView(self.text), embed=None)

    @ui.button(label='Серверное', style=discord.ButtonStyle.success, emoji="🖥️")
    async def server(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="Выберите канал для отправки объявления:", view=BroadcastChannelSelectView(self.text), embed=None)

    async def _go_to_photo(self, interaction, targets):
        view = BroadcastPhotoView(interaction.guild, interaction.user, self.text, targets)
        embed = discord.Embed(
            title='🖼️ Добавить изображение?',
            description=f'Выбрано получателей: **{len([t for t in targets if isinstance(t, discord.Member) and not t.bot]) if isinstance(targets[0], discord.Member) else 1}**\n\nХотите прикрепить фото?',
            color=0x2b2d31
        )
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.response.edit_message(embed=embed, view=view)

class BroadcastRoleSelectView(ui.View):
    def __init__(self, text):
        super().__init__(timeout=60)
        self.text = text

    @ui.select(cls=ui.RoleSelect, placeholder="Выберите роль...")
    async def select_role(self, interaction: discord.Interaction, select: ui.RoleSelect):
        role = select.values[0]
        targets = [m for m in role.members if not m.bot]
        if not targets:
            await interaction.response.send_message(f"❌ В роли {role.mention} нет участников!", ephemeral=True)
            return
        
        view = BroadcastPhotoView(interaction.guild, interaction.user, self.text, targets)
        await interaction.response.edit_message(content=f"Выбрана роль: {role.mention}", view=view, embed=None)

class BroadcastUserSelectView(ui.View):
    def __init__(self, text):
        super().__init__(timeout=60)
        self.text = text

    @ui.select(cls=ui.UserSelect, placeholder="Выберите пользователя...")
    async def select_user(self, interaction: discord.Interaction, select: ui.UserSelect):
        target = select.values[0]
        view = BroadcastPhotoView(interaction.guild, interaction.user, self.text, [target])
        await interaction.response.edit_message(content=f"Выбран пользователь: {target.mention}", view=view, embed=None)


class BroadcastChannelSelectView(ui.View):
    def __init__(self, text):
        super().__init__(timeout=60)
        self.text = text

    @ui.select(cls=ui.ChannelSelect, channel_types=[discord.ChannelType.text], placeholder="Выберите канал...")
    async def select_channel(self, interaction: discord.Interaction, select: ui.ChannelSelect):
        channel = select.values[0]
        view = BroadcastPhotoView(interaction.guild, interaction.user, self.text, [channel])
        await interaction.response.edit_message(content=f"Выбран канал: {channel.mention}", view=view, embed=None)


class BroadcastPhotoView(ui.View):
    def __init__(self, guild, author, text, targets):
        super().__init__(timeout=60)
        self.guild = guild
        self.author = author
        self.text = text
        self.targets = targets

    @ui.button(label='📸 С фото', style=discord.ButtonStyle.primary)
    async def with_photo(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=discord.Embed(
                title='⌛ Ожидание файла...',
                description='Отправьте изображение прямо в этот канал в течение 60 секунд.',
                color=0xfee75c
            ),
            view=None
        )

        def check(m):
            return (
                m.author == interaction.user 
                and m.channel == interaction.channel 
                and m.attachments 
                and m.attachments[0].content_type.startswith('image/')
            )

        try:
            msg = await bot.wait_for('message', check=check, timeout=60)
            attachment = msg.attachments[0]
            # Скачиваем изображение
            image_bytes = await attachment.read()
            filename = attachment.filename

            # Удаляем сообщение с фото из канала
            try:
                await msg.delete()
            except discord.HTTPException:
                pass

            await self._do_broadcast(interaction, image_bytes, filename)

        except asyncio.TimeoutError:
            await interaction.edit_original_response(
                embed=discord.Embed(
                    title='⌛ Время вышло!',
                    description='Вы не отправили изображение вовремя. Попробуйте снова.',
                    color=0xed4245
                ),
                view=None
            )

    @ui.button(label='📧 Без фото', style=discord.ButtonStyle.gray)
    async def no_photo(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=discord.Embed(
                title='⌛ Рассылка в процессе...',
                description=f'Отправка сообщений участникам сервера **{self.guild.name}**...',
                color=0xfee75c
            ),
            view=None
        )
        await self._do_broadcast(interaction, None, None)

    async def _do_broadcast(self, interaction: discord.Interaction, image_bytes: bytes | None, filename: str | None):
        """Выполняет рассылку всем участникам или в канал."""
        sent = 0
        failed = 0

        # Структурируем текст в стиле Premium V2 (без лишних заголовков)
        formatted_text = (
            f"## 🛰️ Передача данных: Объявление\n"
            f"──────────────────────────\n"
            f"{self.text}\n\n"
            f"──────────────────────────\n"
            f"📊 **Информация об отправке:**\n"
            f"┌ 🪪 **Отправитель:** `{self.author.display_name}`\n"
            f"├ 📅 **Дата:** `{discord.utils.utcnow().strftime('%d.%m.%Y')}`\n"
            f"└ 🕒 **Время:** `{discord.utils.utcnow().strftime('%H:%M')} (МСК)`\n\n"
            f"⚠️ *Данное сообщение является официальной директивой штаба Министерства Обороны.*"
        )

        embed = discord.Embed(
            description=formatted_text,
            color=0x2b2d31
        )
        
        # Кнопка для перехода на сервер (Discord Components V2 Style)
        view = ui.View()
        view.add_item(ui.Button(
            label="Перейти на сервер", 
            url=f"https://discord.com/channels/{self.guild.id}",
            emoji="🔗"
        ))

        # Если есть изображение — прикрепляем к embed
        if image_bytes and filename:
            embed.set_image(url=f'attachment://{filename}')

        # Обновляем статус
        await interaction.edit_original_response(
            embed=discord.Embed(
                title='⌛ Рассылка в процессе...',
                description=f'Выполняется передача данных...',
                color=0xfee75c
            ),
            view=None
        )

        # Рассылка
        for target in self.targets:
            try:
                # Если это не участник, пытаемся получить полноценный объект канала (для ChannelSelect)
                if not isinstance(target, discord.Member) and hasattr(target, 'id'):
                    channel = self.guild.get_channel(target.id)
                    if channel:
                        target = channel

                # Если цель - канал (Серверное)
                if isinstance(target, (discord.TextChannel, discord.Thread, discord.VoiceChannel, discord.StageChannel)):
                    if image_bytes and filename:
                        file = discord.File(io.BytesIO(image_bytes), filename=filename)
                        await target.send(embed=embed, file=file, view=view)
                    else:
                        await target.send(embed=embed, view=view)
                    sent += 1
                # Если цель - участник (Всеобщее, По роли, Личное)
                elif isinstance(target, discord.Member):
                    if target.bot:
                        continue
                    if image_bytes and filename:
                        file = discord.File(io.BytesIO(image_bytes), filename=filename)
                        await target.send(embed=embed, file=file, view=view)
                    else:
                        await target.send(embed=embed, view=view)
                    sent += 1
                else:
                    # Если тип не подошел, считаем ошибкой только если это был единственный таргет
                    if len(self.targets) == 1:
                        failed += 1
            except (discord.Forbidden, discord.HTTPException) as e:
                print(f"Broadcast error for {target}: {e}")
                failed += 1

        # Итоговый результат
        result_embed = discord.Embed(
            title='✅ Рассылка завершена!',
            color=0x57f287
        )
        result_embed.add_field(name='📩 Доставлено', value=f'**{sent}**', inline=True)
        result_embed.add_field(name='❌ Не доставлено', value=f'**{failed}**', inline=True)
        result_embed.add_field(
            name='📝 Текст',
            value=self.text[:200] + ('...' if len(self.text) > 200 else ''),
            inline=False
        )
        result_embed.add_field(
            name='🖼️ Изображение',
            value='Прикреплено ✅' if image_bytes else 'Нет',
            inline=True
        )

        await interaction.edit_original_response(embed=result_embed)


# ═══════════════════════════════════════════
#  Панель с кнопкой рассылки
# ═══════════════════════════════════════════
class BroadcastPanel(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(
        label='Отправить рассылку',
        style=discord.ButtonStyle.blurple,
        emoji='\U0001f4e8',
        custom_id='broadcast_button'
    )
    async def broadcast_button(self, interaction: discord.Interaction, button: ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                '\u274c Только администраторы могут отправлять рассылку!',
                ephemeral=True
            )
            return

        modal = BroadcastModal()
        await interaction.response.send_modal(modal)


# ═══════════════════════════════════════════
#  События бота
# ═══════════════════════════════════════════


@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
    print(f"Message from {message.author}: {message.content}", flush=True)
    await bot.process_commands(message)

async def setup_broadcast_panels():
    # Отправляем панель рассылки в каналы
    for channel_id in BROADCAST_CHANNEL_IDS:
        channel = bot.get_channel(channel_id)
        if channel:
            try:
                async for msg in channel.history(limit=50):
                    if msg.author == bot.user:
                        await msg.delete()

                embed = discord.Embed(
                    title='🛠️ АРМЕЙСКИЙ ЦЕНТР УПРАВЛЕНИЯ',
                    description=(
                        "Добро пожаловать в систему административного контроля.\n\n"
                        "### 📋 Доступные Модули:\n"
                        "📢 **ИНФО-ЦЕНТР:** Глобальные объявления и рассылки.\n"
                        "🛑 **ДИСЦИПЛИНА:** Управление взысканиями и выговорами.\n"
                        "🎖️ **КАДРЫ:** Принятие на службу и управление составом.\n"
                        "🔒 **ССО:** Контроль набора в спецподразделения.\n\n"
                        "> **Примечание:** Все действия фиксируются в базе данных штаба."
                    ),
                    color=0x2b2d31
                )
                embed.set_image(url="https://i.imgur.com/your_army_banner.png") # Placeholder, but can be updated
                embed.set_footer(text='Military Management OS v3.5 | Secure Connection Established', icon_url=bot.user.display_avatar.url)
                await channel.send(embed=embed, view=AdminControlPanel())
                print(f'Management Panel created in #{channel.name}', flush=True)
            except Exception as e:
                print(f'Error creating panel in {channel_id}: {e}', flush=True)
        else:
            print(f'[!] Channel {channel_id} not found!', flush=True)

    # Обновляем таблицу XP
    try:
        await update_xp_leaderboard()
        print('XP leaderboard updated!', flush=True)
    except Exception as e:
        print(f'Error updating leaderboard: {e}', flush=True)

# ═══════════════════════════════════════════
#  Контрактная служба ССО
# ═══════════════════════════════════════════

class SSOContractModal(ui.Modal, title='Заявка в ССО'):
    roblox_nick = ui.TextInput(label='Ваш никнейм Roblox', placeholder='Введите ник...', min_length=3, max_length=50)
    shooting = ui.TextInput(label='Оценка стрельбы (1–10)', placeholder='Например: 8', min_length=1, max_length=2)
    tactics = ui.TextInput(label='Оценка тактики (1–10)', placeholder='Например: 7', min_length=1, max_length=2)
    discipline = ui.TextInput(label='Готовность к дисциплине (да / нет)', placeholder='Да', min_length=2, max_length=3)
    activity = ui.TextInput(label='Онлайн (часов в день)', placeholder='Например: 4', min_length=1, max_length=10)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        
        guild = interaction.guild
        category = guild.get_channel(SSO_CATEGORY_ID)
        
        if not category or not isinstance(category, discord.CategoryChannel):
            await interaction.followup.send("❌ Ошибка: Категория заявок не найдена.", ephemeral=True)
            return

        # Получаем и увеличиваем счетчик в БД
        with sqlite3.connect('army.db') as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE counters SET value = value + 1 WHERE name = 'sso_tickets'")
            cursor.execute("SELECT value FROM counters WHERE name = 'sso_tickets'")
            ticket_count = cursor.fetchone()[0]
            conn.commit()

        # Настройка прав для канала
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.get_role(XP_ADMIN_ROLE_ID): discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.get_role(RUVP_ROLE_ID): discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }

        # Создание канала
        channel_name = f"заявка-контракт-{ticket_count}"
        ticket_channel = await category.create_text_channel(name=channel_name, overwrites=overwrites)

        embed = discord.Embed(
            title="🎖️ Заявка на контрактную службу",
            description=f"Кандидат: {interaction.user.mention}\nСтатус: `Ожидание`",
            color=0x2b2d31,
            timestamp=discord.utils.utcnow()
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url if interaction.user.display_avatar else None)
        
        embed.add_field(name="🎮 Roblox Ник", value=f"```{self.roblox_nick.value}```", inline=False)
        embed.add_field(name="🎯 Навыки стрельбы", value=f"```ansi\n\u001b[1;32m{self.shooting.value}/10\u001b[0m\n```", inline=True)
        embed.add_field(name="🧠 Тактика / Команда", value=f"```ansi\n\u001b[1;34m{self.tactics.value}/10\u001b[0m\n```", inline=True)
        embed.add_field(name="🛡️ Дисциплина", value=f"```{self.discipline.value}```", inline=True)
        embed.add_field(name="⏰ Активность", value=f"```{self.activity.value}```", inline=False)
        
        embed.set_footer(text="Силы Специальных Операций | Бобруйск RP", icon_url=interaction.guild.icon.url if interaction.guild.icon else None)
        
        view = SSOApplicationTicketView(applicant_id=interaction.user.id)
        await ticket_channel.send(embed=embed, view=view)
        
        await interaction.followup.send(f"✅ Ваша заявка создана в канале {ticket_channel.mention}", ephemeral=True)

class SSOContractView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label='Кандидировать', style=discord.ButtonStyle.success, custom_id='sso_apply_button')
    async def apply(self, interaction: discord.Interaction, button: ui.Button):
        with sqlite3.connect('army.db') as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM counters WHERE name = 'sso_locked'")
            is_locked = cursor.fetchone()[0]
            
        if is_locked == 1:
            await interaction.response.send_message("❌ Набор в ССО временно **ЗАКРЫТ**. Следите за новостями!", ephemeral=True)
            return
            
        await interaction.response.send_modal(SSOContractModal())

class SSOApplicationTicketView(ui.View):
    def __init__(self, applicant_id):
        super().__init__(timeout=None)
        self.applicant_id = applicant_id

    @ui.button(label='Рассмотреть', style=discord.ButtonStyle.secondary, custom_id='sso_review')
    async def review(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [XP_ADMIN_ROLE_ID, RUVP_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return
            
        await interaction.response.send_message(f"⌛ Заявка рассматривается сотрудником {interaction.user.mention}")
        button.disabled = True
        await interaction.message.edit(view=self)

    @ui.button(label='Принять', style=discord.ButtonStyle.success, custom_id='sso_accept')
    async def accept(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [XP_ADMIN_ROLE_ID, RUVP_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return
            
        await interaction.response.defer()
        applicant = interaction.guild.get_member(self.applicant_id)
        if applicant:
            # Вызываем общую логику принятия (8 ролей)
            await process_accept_logic(interaction, applicant)
            await interaction.followup.send(f"✅ Кандидат {applicant.mention} официально зачислен в ряды!")
        
        await interaction.channel.send("⚠️ Канал будет удален через 10 секунд...")
        await asyncio.sleep(10)
        await interaction.channel.delete()

    @ui.button(label='Отказать', style=discord.ButtonStyle.danger, custom_id='sso_reject')
    async def reject(self, interaction: discord.Interaction, button: ui.Button):
        has_role = any(r.id in [XP_ADMIN_ROLE_ID, RUVP_ROLE_ID] for r in interaction.user.roles)
        if not interaction.user.guild_permissions.administrator and not has_role:
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return
            
        await interaction.response.defer()
        await interaction.followup.send("❌ Заявка отклонена. Канал будет удален через 10 секунд...")
        await asyncio.sleep(10)
        await interaction.channel.delete()


async def setup_sso_panel():
    channel = bot.get_channel(SSO_RECRUIT_CHANNEL_ID)
    if channel:
        try:
            async for msg in channel.history(limit=20):
                if msg.author == bot.user:
                    await msg.delete()
            
            with sqlite3.connect('army.db') as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT value FROM counters WHERE name = 'sso_locked'")
                is_locked = cursor.fetchone()[0]

            if is_locked == 1:
                text = "🛡️ **Набор в Силы Специальных Операций ВРЕМЕННО ЗАКРЫТ.**\nСледите за объявлениями штаба."
                await channel.send(content=text)
            else:
                text = (
                    "📢 Если вы хотите заключить контрактную службу в **Силах Специальных Операций** — нажмите на кнопку ниже и оставьте заявку.\n\n"
                    "Станьте частью элитного подразделения уже сегодня. Мы ищем дисциплинированных и преданных своему делу бойцов."
                )
                await channel.send(content=text, view=SSOContractView())
            
            print(f"SSO Panel updated in #{channel.name} (Locked: {is_locked})", flush=True)
        except Exception as e:
            print(f"Error setting up SSO panel: {e}", flush=True)

@bot.event
async def on_ready():
    # Проверка Opus для звука
    if not discord.opus.is_loaded():
        try:
            # Используем ПОЛНЫЙ путь для загрузки DLL
            opus_path = os.path.join(os.getcwd(), 'opus.dll')
            if os.path.exists(opus_path):
                discord.opus.load_opus(opus_path)
            else:
                discord.opus.load_opus('libopus-0.x64.dll') 
        except Exception as e:
            print(f"Ошибка загрузки Opus: {e}")
            
    print(f'Bot {bot.user} started!', flush=True)
    print(f'Opus (звук) загружен: {discord.opus.is_loaded()}', flush=True)
    
    init_db()
    bot.add_view(AdminControlPanel())
    bot.add_view(SSOContractView())
    asyncio.create_task(setup_broadcast_panels())
    asyncio.create_task(setup_sso_panel())
    
    # Инициализация отслеживания для тех, кто уже в голосе
    for guild in bot.guilds:
        for voice_channel in guild.voice_channels:
            for member in voice_channel.members:
                if not member.bot:
                    voice_tracking[member.id] = time.time()


@bot.command(name='принять')
async def accept_member_prefix(ctx, member: discord.Member):
    """Выдает набор ролей новому участнику (префиксная команда)"""
    # Проверка прав (Админ, Управление ролями или Военкомат)
    has_role = isinstance(ctx.author, discord.Member) and XP_ADMIN_ROLE_ID in [r.id for r in ctx.author.roles]
    if not ctx.author.guild_permissions.administrator and not ctx.author.guild_permissions.manage_roles and not has_role:
        await ctx.send("❌ У вас нет прав для зачисления участников!")
        return
        
    await process_accept_logic(ctx, member)

@bot.tree.command(name='принять', description='Выдать начальные роли участнику')
@app_commands.describe(member='Участник для зачисления')
async def accept_member_slash(interaction: discord.Interaction, member: discord.Member):
    """Выдает набор ролей новому участнику (слеш-команда)"""
    # Проверка прав
    has_role = isinstance(interaction.user, discord.Member) and XP_ADMIN_ROLE_ID in [r.id for r in interaction.user.roles]
    if not interaction.user.guild_permissions.administrator and not interaction.user.guild_permissions.manage_roles and not has_role:
        await interaction.response.send_message("❌ У вас нет прав для зачисления участников!", ephemeral=True)
        return
        
    await interaction.response.defer()
    await process_accept_logic(interaction, member)

async def process_accept_logic(target, member):
    """Общая логика зачисления для префиксной и слеш-команды"""
    is_interaction = isinstance(target, discord.Interaction)
    guild = target.guild if is_interaction else target.guild
    
    roles_to_add = []
    for rid in ACCEPT_ROLES_IDS:
        role = guild.get_role(rid)
        if role:
            roles_to_add.append(role)
            
    if not roles_to_add:
        msg = "❌ Не удалось найти указанные роли на этом сервере. Проверьте ID."
        if is_interaction: await target.followup.send(msg)
        else: await target.send(msg)
        return
        
    try:
        await member.add_roles(*roles_to_add)
        embed = discord.Embed(
            title="🎖️ Зачисление в ряды",
            description=f"Участник {member.mention} был успешно принят и зачислен!\nВыдано ролей: **{len(roles_to_add)}**",
            color=0x57f287
        )
        embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else None)
        
        if is_interaction: await target.followup.send(embed=embed)
        else: await target.send(embed=embed)
    except discord.Forbidden:
        msg = "❌ Ошибка: У бота нет прав на выдачу этих ролей. Убедитесь, что роль бота находится **выше** выдаваемых ролей."
        if is_interaction: await target.followup.send(msg)
        else: await target.send(msg)
    except Exception as e:
        msg = f"❌ Произошла ошибка: {e}"
        if is_interaction: await target.followup.send(msg)
        else: await target.send(msg)


@bot.command()
@commands.has_permissions(administrator=True)
async def sync(ctx):
    """Синхронизирует слеш-команды для текущего сервера и удаляет дубликаты"""
    # Копируем команды для текущего сервера
    bot.tree.copy_global_to(guild=ctx.guild)
    
    # Очищаем глобальные команды, чтобы не было дубликатов (x2 или x3)
    bot.tree.clear_commands(guild=None)
    await bot.tree.sync(guild=None)
    
    # Синхронизируем команды для текущего сервера
    synced = await bot.tree.sync(guild=ctx.guild)
    await ctx.send(f'✅ Синхронизировано {len(synced)} команд для этого сервера. Дубликаты удалены!')


@bot.command()
async def ping(ctx):
    await ctx.send('Pong!')


bot.run(TOKEN)