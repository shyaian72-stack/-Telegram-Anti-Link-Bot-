# Telegram Anti-Link Bot (Render)

## Features
- Group/supergroup members' common links and Telegram hidden text links are detected.
- Group owners/admins may post links.
- Member link messages are deleted and warnings are counted per user per group.
- Third violation triggers a kick (temporary ban followed by unban).
- `/linkstatus` lets an admin check the bot's moderation settings.

## Deploy on Render
1. Upload these files to a GitHub repository.
2. In Render, create a **New Web Service** and connect that repository.
3. Render can use `render.yaml`; alternatively set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `python bot.py`
4. In Render → Environment, add `BOT_TOKEN` with the token from `@BotFather`.
   Do not put the token in source code or share it publicly.
5. Deploy the service.
6. Add the bot to your Telegram group and promote it to admin with **Delete Messages** and **Ban Users** permissions.
7. Test with a regular member account. Admin links are allowed.

## Important limitations
- Render Free web services may sleep or restart, so the bot is not guaranteed to run 24/7.
- The local SQLite database on a free service may be lost during redeploy/restart. Warning counts are therefore not guaranteed to persist permanently unless you use persistent storage or an external database.
- This is a basic link filter. It catches common URL forms and Telegram URL entities, but no filter catches every possible obfuscated link.
- Bot admins must be able to delete messages and ban users. If Telegram API permissions fail, check the bot's admin role.
- The bot cannot remove a message it lacks permission to delete. It also cannot reliably moderate messages sent before it was added.
