[README.md](https://github.com/user-attachments/files/36761354/README.md)
# Social Discord Bot

## Установка (Windows)
1. Установи Python 3.10 или новее.
2. Распакуй архив в отдельную папку.
3. Открой `.env.example`, вставь токен бота и при необходимости ID каналов.
4. Сохрани файл под именем `.env` в той же папке, где `social_bot.py`.
5. Открой PowerShell в этой папке и выполни:
   ```powershell
   py -m pip install -r requirements.txt
   py social_bot.py
   ```

## Настройка Discord Developer Portal
В разделе Bot включи **Message Content Intent** и **Server Members Intent**. Пригласи бота на сервер с разрешениями Send Messages, Embed Links, Add Reactions, Read Message History и Use Application Commands.

## Настройки .env
- `DISCORD_TOKEN` — токен бота (никому не отправляй и не загружай на GitHub).
- `GUILD_ID` — необязательно; ID сервера для быстрой синхронизации slash-команд. Пустое значение — глобальная синхронизация.
- `CONFESSION_CHANNEL_ID` — необязательно; ID канала для `/confess`.
- `IDLE_CHANNEL_ID` — необязательно; ID канала, где бот пишет при долгой тишине.
- `IDLE_HOURS` — количество часов тишины, по умолчанию 3.

## Команды
Старые: `/hello`, `/talk`, `/poll`, `/coin`, `/8ball`.
Новые: `/topic`, `/truth_or_dare`, `/would_you_rather`, `/confess`, `/unpopular`, `/hug`, `/pat`, `/slap`, `/bite`, `/ship`, `/marry`, `/divorce`, `/roast`, `/compliment`, `/who_is`, `/story`, `/spy`, `/mafia`, `/duel`, `/rep`, `/profile`, `/top_chatters`.

Репутацию можно выдать также ответом на сообщение участника с `+` или `спасибо`. Повторно повысить репутацию тому же участнику можно на следующий день.

## Важно
- Discord slash-команды используют латинские имена; русские варианты указаны в описаниях.
- Для `/confess` настрой `CONFESSION_CHANNEL_ID`.
- Автоматическое оживление тишины работает только если задан `IDLE_CHANNEL_ID`.
- GIF-действия дают ссылки на подборки Tenor, а не встраивают случайную GIF-картинку напрямую.
- `/mafia` — облегчённый режим тайной роли: один игрок получает роль мафии, остальные — мирных жителей. `/spy` — режим шпиона с секретным словом.
- `/top_chatters` показывает активность за последние 7 дней, начиная с установки этой версии бота.
- Данные профилей и браков сохраняются в `social_bot.sqlite3`; не удаляй этот файл, если хочешь сохранить статистику.
