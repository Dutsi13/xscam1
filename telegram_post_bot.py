import json
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = "8648072212:AAEyM42o3-MaMh-3Tj88Obg2ByY-tXjqsO8"
STATE_FILE = Path(__file__).with_name("bot_memory.json")
LEGACY_STATE_FILE = Path(__file__).with_name("bot_state.json")

CODE_ADMINS = [
    {"id": 7785932103, "username": "stv18"},
]

DEFAULT_START_TEXT = (
    "👤Добро Пожаловать в X-SCAM (https://t.me/Xscam_Community)\n\n"
    "👋 Привет, ты попал в бота от проекта X-Scam (https://t.me/Xscam_Community)\n\n"
    "⚠️Если вас обманули, вы можете слить скамера в предложку "
    "(https://t.me/+ywX887f10lU4NTY6)\n\n"
    "❗ У нас есть чат для Поиска гарантов (https://t.me/+MEzPWQcIl5djNmE6). "
    "Там всегда найдёте гаранта, который поможет безопасно купить/продать игровую ценность.\n\n"
    "🔎Проверить на скам: /check @Тег_Человека (или ответом на сообщение)\n"
    "Проверить себя: /me"
)

DEFAULT_MENU_BUTTONS = [
    ("profile", "Мой Профиль", "Здесь будет ваш профиль."),
    ("guarantors", "Список Гарантов", "Здесь будет список гарантов."),
    ("deal", "Провести сделку через гаранта", "Здесь будет инструкция по сделке через гаранта."),
    ("report", "Слить Скамера", "Здесь будет форма для отправки жалобы на скамера."),
    ("commands", "Команды", "Здесь будет список команд бота."),
    ("about", "О проекте", "Здесь будет информация о проекте X-SCAM."),
]

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

state = {
    "admins": [],
    "known_users": {},
    "start_message": {
        "text": DEFAULT_START_TEXT,
        "photo_file_id": None,
        "sticker_file_id": None,
        "buttons": [],
    },
    "sections": {},
    "menu_buttons": {},
}


def read_json_file(path: Path) -> Optional[Dict]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read json file: %s", path)
        return None


def normalize_username(username: Optional[str]) -> Optional[str]:
    if not username:
        return None
    return username.lower().lstrip("@")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9а-яА-Я_-]+", "_", value.strip().lower())
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "section"


def build_default_menu_buttons() -> Dict[str, Dict]:
    return {
        key: {
            "label": label,
            "text": text,
            "photo_file_id": None,
            "sticker_file_id": None,
            "buttons": [],
        }
        for key, label, text in DEFAULT_MENU_BUTTONS
    }


def build_state_defaults() -> Dict:
    return {
        "admins": [],
        "known_users": {},
        "start_message": {
            "text": DEFAULT_START_TEXT,
            "photo_file_id": None,
            "sticker_file_id": None,
            "buttons": [],
        },
        "sections": {},
        "menu_buttons": build_default_menu_buttons(),
    }


def ensure_state_shape() -> None:
    defaults = build_state_defaults()
    for key, value in defaults.items():
        if key not in state:
            state[key] = value

    state["known_users"] = state.get("known_users", {})
    state["sections"] = state.get("sections", {})
    state["menu_buttons"] = state.get("menu_buttons", {})

    start_message = state.get("start_message", {})
    state["start_message"] = {
        "text": start_message.get("text") or DEFAULT_START_TEXT,
        "photo_file_id": start_message.get("photo_file_id"),
        "sticker_file_id": start_message.get("sticker_file_id"),
        "buttons": start_message.get("buttons", []),
    }

    merged_admins: List[Dict[str, Optional[str]]] = []
    seen_ids = set()
    for admin in CODE_ADMINS + state.get("admins", []):
        try:
            admin_id = int(admin["id"])
        except Exception:
            continue
        if admin_id in seen_ids:
            continue
        seen_ids.add(admin_id)
        merged_admins.append(
            {
                "id": admin_id,
                "username": normalize_username(admin.get("username")),
            }
        )
    state["admins"] = merged_admins

    for slug, section in list(state["sections"].items()):
        state["sections"][slug] = {
            "title": section.get("title") or slug,
            "text": section.get("text") or f"Раздел {section.get('title') or slug}",
            "photo_file_id": section.get("photo_file_id"),
            "sticker_file_id": section.get("sticker_file_id"),
            "buttons": section.get("buttons", []),
        }

    default_menu_buttons = build_default_menu_buttons()
    for key, default_item in default_menu_buttons.items():
        item = state["menu_buttons"].get(key, {})
        state["menu_buttons"][key] = {
            "label": item.get("label") or default_item["label"],
            "text": item.get("text") or default_item["text"],
            "photo_file_id": item.get("photo_file_id"),
            "sticker_file_id": item.get("sticker_file_id"),
            "buttons": item.get("buttons", []),
        }


def load_state() -> None:
    global state
    loaded_state = read_json_file(STATE_FILE)
    if loaded_state is None and LEGACY_STATE_FILE.exists():
        loaded_state = read_json_file(LEGACY_STATE_FILE)
        if loaded_state is not None:
            logger.info("Legacy state migrated from %s to %s", LEGACY_STATE_FILE, STATE_FILE)

    if loaded_state is None:
        state = build_state_defaults()
    else:
        state = loaded_state

    ensure_state_shape()
    save_state()


def save_state() -> None:
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def is_admin(user_id: int) -> bool:
    return any(admin["id"] == user_id for admin in state["admins"])


def register_user(update: Update) -> None:
    user = update.effective_user
    if not user:
        return
    username = normalize_username(user.username)
    changed = False
    if username:
        payload = {
            "id": user.id,
            "username": username,
            "full_name": user.full_name,
        }
        if state["known_users"].get(username) != payload:
            state["known_users"][username] = payload
            changed = True
    if changed:
        save_state()


def parse_buttons(raw: str) -> Tuple[List[List[Dict[str, str]]], List[str]]:
    errors: List[str] = []
    rows_map: Dict[int, Dict[int, Dict[str, str]]] = {}
    cleaned = raw.strip()
    if not cleaned or cleaned == "-":
        return [], errors

    sequential_row = 1
    for idx, line in enumerate(cleaned.splitlines(), start=1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 2:
            text, url = parts
            row_num, col_num = sequential_row, 1
            sequential_row += 1
        elif len(parts) == 3:
            pos, text, url = parts
            if "," not in pos:
                errors.append(f"Строка {idx}: позиция должна быть в формате row,col")
                continue
            row_str, col_str = [x.strip() for x in pos.split(",", 1)]
            if not row_str.isdigit() or not col_str.isdigit():
                errors.append(f"Строка {idx}: row и col должны быть числами")
                continue
            row_num, col_num = int(row_str), int(col_str)
        else:
            errors.append(f"Строка {idx}: используй `text | url` или `row,col | text | url`")
            continue

        if not text:
            errors.append(f"Строка {idx}: пустой текст кнопки")
            continue
        if not (url.startswith("http://") or url.startswith("https://")):
            errors.append(f"Строка {idx}: ссылка должна начинаться с http:// или https://")
            continue

        rows_map.setdefault(row_num, {})
        if col_num in rows_map[row_num]:
            errors.append(f"Строка {idx}: позиция {row_num},{col_num} уже занята")
            continue
        rows_map[row_num][col_num] = {"text": text, "url": url}

    rows: List[List[Dict[str, str]]] = []
    for row_num in sorted(rows_map):
        rows.append([rows_map[row_num][col_num] for col_num in sorted(rows_map[row_num])])
    return rows, errors


def make_markup(button_rows: List[List[Dict[str, str]]]) -> Optional[InlineKeyboardMarkup]:
    if not button_rows:
        return None
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(button["text"], url=button["url"]) for button in row]
            for row in button_rows
        ]
    )


def build_user_reply_keyboard() -> ReplyKeyboardMarkup:
    order = [key for key, _, _ in DEFAULT_MENU_BUTTONS]
    rows: List[List[KeyboardButton]] = []
    for idx in range(0, len(order), 2):
        row: List[KeyboardButton] = []
        for key in order[idx : idx + 2]:
            row.append(KeyboardButton(state["menu_buttons"][key]["label"]))
        rows.append(row)
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


def build_start_keyboard() -> Optional[InlineKeyboardMarkup]:
    rows: List[List[InlineKeyboardButton]] = []
    for row in state["start_message"].get("buttons", []):
        rows.append([InlineKeyboardButton(button["text"], url=button["url"]) for button in row])
    for slug, section in state["sections"].items():
        rows.append([InlineKeyboardButton(section["title"], callback_data=f"open_section:{slug}")])
    return InlineKeyboardMarkup(rows) if rows else None


def build_admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Изменить /start текст", callback_data="admin:start:text")],
            [InlineKeyboardButton("Изменить /start фото", callback_data="admin:start:photo")],
            [InlineKeyboardButton("Изменить /start стикер", callback_data="admin:start:sticker")],
            [InlineKeyboardButton("Изменить /start кнопки", callback_data="admin:start:buttons")],
            [InlineKeyboardButton("Пользовательские кнопки", callback_data="admin:usermenu:list")],
            [InlineKeyboardButton("Управление вкладками", callback_data="admin:sections:list")],
            [InlineKeyboardButton("Список админов", callback_data="admin:list")],
        ]
    )


def build_section_admin_menu(slug: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Текст вкладки", callback_data=f"admin:section:text:{slug}")],
            [InlineKeyboardButton("Фото вкладки", callback_data=f"admin:section:photo:{slug}")],
            [InlineKeyboardButton("Стикер вкладки", callback_data=f"admin:section:sticker:{slug}")],
            [InlineKeyboardButton("Кнопки вкладки", callback_data=f"admin:section:buttons:{slug}")],
            [InlineKeyboardButton("Удалить вкладку", callback_data=f"admin:section:delete:{slug}")],
            [InlineKeyboardButton("Назад", callback_data="admin:sections:list")],
        ]
    )


def build_user_menu_admin_list() -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for key, _, _ in DEFAULT_MENU_BUTTONS:
        rows.append([InlineKeyboardButton(state["menu_buttons"][key]["label"], callback_data=f"admin:usermenu:item:{key}")])
    rows.append([InlineKeyboardButton("Назад", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def build_user_menu_item_admin(item_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Изменить название кнопки", callback_data=f"admin:usermenu:label:{item_key}")],
            [InlineKeyboardButton("Изменить текст кнопки", callback_data=f"admin:usermenu:text:{item_key}")],
            [InlineKeyboardButton("Изменить фото кнопки", callback_data=f"admin:usermenu:photo:{item_key}")],
            [InlineKeyboardButton("Изменить стикер кнопки", callback_data=f"admin:usermenu:sticker:{item_key}")],
            [InlineKeyboardButton("Изменить inline-кнопки", callback_data=f"admin:usermenu:buttons:{item_key}")],
            [InlineKeyboardButton("Назад", callback_data="admin:usermenu:list")],
        ]
    )


def admin_list_text() -> str:
    lines = ["👮 Админы:"]
    for admin in state["admins"]:
        username = f"@{admin['username']}" if admin.get("username") else "без username"
        lines.append(f"• {admin['id']} - {username}")
    return "\n".join(lines)


def sections_list_text() -> str:
    if not state["sections"]:
        return "Вкладок пока нет."
    lines = ["📚 Текущие вкладки:"]
    for slug, section in state["sections"].items():
        lines.append(f"• {section['title']} (`{slug}`)")
    return "\n".join(lines)


def sections_list_markup() -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton("➕ Добавить вкладку", callback_data="admin:section:new")]
    ]
    for slug, section in state["sections"].items():
        rows.append([InlineKeyboardButton(section["title"], callback_data=f"admin:section:edit:{slug}")])
    rows.append([InlineKeyboardButton("Назад", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def user_menu_list_text() -> str:
    lines = ["⌨️ Пользовательские кнопки:"]
    for key, _, _ in DEFAULT_MENU_BUTTONS:
        lines.append(f"• {state['menu_buttons'][key]['label']} (`{key}`)")
    return "\n".join(lines)


def user_menu_item_text(item_key: str) -> str:
    item = state["menu_buttons"][item_key]
    return f"Кнопка: {item['label']}\n\nТекст внутри:\n{item['text']}"


async def safe_edit_or_reply(query, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> None:
    try:
        await query.edit_message_text(text, reply_markup=reply_markup)
    except Exception:
        await query.message.reply_text(text, reply_markup=reply_markup)


async def send_content(
    chat_id: int,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    photo_file_id: Optional[str] = None,
    sticker_file_id: Optional[str] = None,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    if photo_file_id:
        await context.bot.send_photo(
            chat_id=chat_id,
            photo=photo_file_id,
            caption=text,
            reply_markup=reply_markup,
        )
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )

    if sticker_file_id:
        await context.bot.send_sticker(chat_id=chat_id, sticker=sticker_file_id)


async def send_configured_message(
    chat_id: int,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    photo_file_id: Optional[str],
    sticker_file_id: Optional[str],
    reply_markup: Optional[InlineKeyboardMarkup],
) -> None:
    await send_content(
        chat_id=chat_id,
        context=context,
        text=text,
        photo_file_id=photo_file_id,
        sticker_file_id=sticker_file_id,
        reply_markup=reply_markup,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    await send_configured_message(
        chat_id=update.effective_chat.id,
        context=context,
        text=state["start_message"]["text"],
        photo_file_id=state["start_message"].get("photo_file_id"),
        sticker_file_id=state["start_message"].get("sticker_file_id"),
        reply_markup=build_start_keyboard(),
    )
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text="Выберите нужный раздел на клавиатуре ниже.",
        reply_markup=build_user_reply_keyboard(),
    )


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    await update.message.reply_text("Команда /check пока подготовлена как заглушка. Дальше можем добавить проверку по базе скамеров.")


async def me_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    await update.message.reply_text("Команда /me пока подготовлена как заглушка. Дальше можем вывести профиль и историю проверок.")


async def admins(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Эта команда доступна только администраторам.")
        return

    context.user_data.pop("admin_action", None)
    context.user_data.pop("section_slug", None)
    context.user_data.pop("menu_button_key", None)
    await update.message.reply_text(
        admin_list_text() + "\n\nВыбери, что хочешь настроить:",
        reply_markup=build_admin_menu(),
    )


async def give_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Эта команда доступна только администраторам.")
        return

    if not context.args:
        await update.message.reply_text("Использование: /giveadmin @username")
        return

    username = normalize_username(context.args[0])
    if not username:
        await update.message.reply_text("Укажи username в формате /giveadmin @username")
        return

    known_user = state["known_users"].get(username)
    if not known_user:
        await update.message.reply_text(
            "Не удалось найти этого пользователя в базе бота. Пусть сначала напишет боту хотя бы /start."
        )
        return

    target_id = int(known_user["id"])
    if is_admin(target_id):
        await update.message.reply_text(f"@{username} уже есть в списке админов.")
        return

    state["admins"].append({"id": target_id, "username": username})
    save_state()
    await update.message.reply_text(f"Админ добавлен: @{username} ({target_id})")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    query = update.callback_query
    if not query:
        return

    await query.answer()
    data = query.data or ""

    if data.startswith("open_section:"):
        slug = data.split("open_section:", 1)[1]
        section = state["sections"].get(slug)
        if not section:
            await query.message.reply_text("Эта вкладка уже удалена или не найдена.")
            return
        await send_configured_message(
            chat_id=query.message.chat_id,
            context=context,
            text=section["text"],
            photo_file_id=section.get("photo_file_id"),
            sticker_file_id=section.get("sticker_file_id"),
            reply_markup=make_markup(section.get("buttons", [])),
        )
        return

    if not is_admin(update.effective_user.id):
        await query.message.reply_text("Только администратор может пользоваться этой панелью.")
        return

    if data == "admin:menu":
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        context.user_data.pop("menu_button_key", None)
        await safe_edit_or_reply(
            query,
            admin_list_text() + "\n\nВыбери, что хочешь настроить:",
            reply_markup=build_admin_menu(),
        )
        return

    if data == "admin:list":
        await safe_edit_or_reply(
            query,
            admin_list_text() + "\n\nКоманда для выдачи прав: /giveadmin @username",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Назад", callback_data="admin:menu")]]
            ),
        )
        return

    if data == "admin:start:text":
        context.user_data["admin_action"] = "start_text"
        await query.message.reply_text("Пришли новый текст для /start одним сообщением.")
        return

    if data == "admin:start:photo":
        context.user_data["admin_action"] = "start_photo"
        await query.message.reply_text("Пришли фото для /start. Если нужно убрать фото, отправь `-`.")
        return

    if data == "admin:start:sticker":
        context.user_data["admin_action"] = "start_sticker"
        await query.message.reply_text("Пришли premium sticker для /start или `-`, чтобы убрать его.")
        return

    if data == "admin:start:buttons":
        context.user_data["admin_action"] = "start_buttons"
        await query.message.reply_text(
            "Пришли кнопки для /start.\n\n"
            "Формат:\n"
            "`Кнопка | https://example.com`\n"
            "или\n"
            "`1,1 | Кнопка | https://example.com`\n\n"
            "Отправь `-`, если кнопки не нужны."
        )
        return

    if data == "admin:usermenu:list":
        await safe_edit_or_reply(
            query,
            user_menu_list_text(),
            reply_markup=build_user_menu_admin_list(),
        )
        return

    if data.startswith("admin:usermenu:item:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["menu_button_key"] = item_key
        await safe_edit_or_reply(
            query,
            user_menu_item_text(item_key),
            reply_markup=build_user_menu_item_admin(item_key),
        )
        return

    if data.startswith("admin:usermenu:label:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "menu_button_label"
        context.user_data["menu_button_key"] = item_key
        await query.message.reply_text("Пришли новое название этой кнопки. Можно с эмодзи.")
        return

    if data.startswith("admin:usermenu:text:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "menu_button_text"
        context.user_data["menu_button_key"] = item_key
        await query.message.reply_text("Пришли новый текст, который будет открываться по этой кнопке.")
        return

    if data.startswith("admin:usermenu:photo:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "menu_button_photo"
        context.user_data["menu_button_key"] = item_key
        await query.message.reply_text("Пришли фото для этой кнопки или `-`, чтобы убрать фото.")
        return

    if data.startswith("admin:usermenu:sticker:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "menu_button_sticker"
        context.user_data["menu_button_key"] = item_key
        await query.message.reply_text("Пришли premium sticker для этой кнопки или `-`, чтобы убрать его.")
        return

    if data.startswith("admin:usermenu:buttons:"):
        item_key = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "menu_button_buttons"
        context.user_data["menu_button_key"] = item_key
        await query.message.reply_text(
            "Пришли inline-кнопки для этого раздела.\n\n"
            "Формат:\n"
            "`Кнопка | https://example.com`\n"
            "или\n"
            "`1,1 | Кнопка | https://example.com`\n\n"
            "Отправь `-`, если кнопки не нужны."
        )
        return

    if data == "admin:sections:list":
        await safe_edit_or_reply(
            query,
            sections_list_text(),
            reply_markup=sections_list_markup(),
        )
        return

    if data == "admin:section:new":
        context.user_data["admin_action"] = "section_new"
        await query.message.reply_text("Пришли название новой вкладки одним сообщением.")
        return

    if data.startswith("admin:section:edit:"):
        slug = data.rsplit(":", 1)[1]
        section = state["sections"].get(slug)
        if not section:
            await query.message.reply_text("Вкладка не найдена.")
            return
        await safe_edit_or_reply(
            query,
            f"Вкладка: {section['title']}\nВыбери, что изменить.",
            reply_markup=build_section_admin_menu(slug),
        )
        return

    if data.startswith("admin:section:text:"):
        slug = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "section_text"
        context.user_data["section_slug"] = slug
        await query.message.reply_text("Пришли новый текст для этой вкладки.")
        return

    if data.startswith("admin:section:photo:"):
        slug = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "section_photo"
        context.user_data["section_slug"] = slug
        await query.message.reply_text("Пришли фото для этой вкладки. Если нужно убрать фото, отправь `-`.")
        return

    if data.startswith("admin:section:sticker:"):
        slug = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "section_sticker"
        context.user_data["section_slug"] = slug
        await query.message.reply_text("Пришли premium sticker для этой вкладки или `-`, чтобы убрать его.")
        return

    if data.startswith("admin:section:buttons:"):
        slug = data.rsplit(":", 1)[1]
        context.user_data["admin_action"] = "section_buttons"
        context.user_data["section_slug"] = slug
        await query.message.reply_text(
            "Пришли кнопки для этой вкладки.\n\n"
            "Формат:\n"
            "`Кнопка | https://example.com`\n"
            "или\n"
            "`1,1 | Кнопка | https://example.com`\n\n"
            "Отправь `-`, если кнопки не нужны."
        )
        return

    if data.startswith("admin:section:delete:"):
        slug = data.rsplit(":", 1)[1]
        section = state["sections"].pop(slug, None)
        save_state()
        title = section["title"] if section else slug
        await query.message.reply_text(f"Вкладка удалена: {title}")
        await query.message.reply_text(
            sections_list_text(),
            reply_markup=sections_list_markup(),
        )
        return


async def handle_user_menu_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not update.message or not update.message.text:
        return False

    incoming_text = update.message.text.strip()
    for item in state["menu_buttons"].values():
        if incoming_text == item["label"]:
            await send_content(
                chat_id=update.effective_chat.id,
                context=context,
                text=item["text"],
                photo_file_id=item.get("photo_file_id"),
                sticker_file_id=item.get("sticker_file_id"),
                reply_markup=make_markup(item.get("buttons", [])),
            )
            return True
    return False


async def handle_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update)
    if not update.message:
        return

    action = context.user_data.get("admin_action")

    if action:
        if not is_admin(update.effective_user.id):
            return
    else:
        if await handle_user_menu_button(update, context):
            return
        if not is_admin(update.effective_user.id):
            return
        return

    if action == "start_text":
        if not update.message.text:
            await update.message.reply_text("Нужен обычный текст одним сообщением.")
            return
        state["start_message"]["text"] = update.message.text
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Текст /start обновлен.")
        return

    if action == "start_photo":
        if update.message.photo:
            state["start_message"]["photo_file_id"] = update.message.photo[-1].file_id
        elif (update.message.text or "").strip() == "-":
            state["start_message"]["photo_file_id"] = None
        else:
            await update.message.reply_text("Пришли фото или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Фото для /start обновлено.")
        return

    if action == "start_sticker":
        if update.message.sticker:
            state["start_message"]["sticker_file_id"] = update.message.sticker.file_id
        elif (update.message.text or "").strip() == "-":
            state["start_message"]["sticker_file_id"] = None
        else:
            await update.message.reply_text("Пришли sticker или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Стикер для /start обновлен.")
        return

    if action == "start_buttons":
        rows, errors = parse_buttons(update.message.text or "")
        if errors:
            await update.message.reply_text("Ошибки в кнопках:\n- " + "\n- ".join(errors))
            return
        state["start_message"]["buttons"] = rows
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Кнопки /start обновлены.")
        return

    menu_button_key = context.user_data.get("menu_button_key")
    menu_button = state["menu_buttons"].get(menu_button_key) if menu_button_key else None

    if action == "menu_button_label":
        label = (update.message.text or "").strip()
        if not label:
            await update.message.reply_text("Название кнопки не должно быть пустым.")
            return
        menu_button["label"] = label
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Название кнопки обновлено.")
        return

    if action == "menu_button_text":
        text = (update.message.text or "").strip()
        if not text:
            await update.message.reply_text("Текст кнопки не должен быть пустым.")
            return
        menu_button["text"] = text
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Текст кнопки обновлен.")
        return

    if action == "menu_button_photo":
        if update.message.photo:
            menu_button["photo_file_id"] = update.message.photo[-1].file_id
        elif (update.message.text or "").strip() == "-":
            menu_button["photo_file_id"] = None
        else:
            await update.message.reply_text("Пришли фото или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Фото кнопки обновлено.")
        return

    if action == "menu_button_sticker":
        if update.message.sticker:
            menu_button["sticker_file_id"] = update.message.sticker.file_id
        elif (update.message.text or "").strip() == "-":
            menu_button["sticker_file_id"] = None
        else:
            await update.message.reply_text("Пришли sticker или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Стикер кнопки обновлен.")
        return

    if action == "menu_button_buttons":
        rows, errors = parse_buttons(update.message.text or "")
        if errors:
            await update.message.reply_text("Ошибки в кнопках:\n- " + "\n- ".join(errors))
            return
        menu_button["buttons"] = rows
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text("Inline-кнопки раздела обновлены.")
        return

    if action == "section_new":
        title = (update.message.text or "").strip()
        if not title:
            await update.message.reply_text("Название вкладки не должно быть пустым.")
            return
        base_slug = slugify(title)
        slug = base_slug
        counter = 2
        while slug in state["sections"]:
            slug = f"{base_slug}_{counter}"
            counter += 1
        state["sections"][slug] = {
            "title": title,
            "text": f"Новый текст для вкладки «{title}»",
            "photo_file_id": None,
            "sticker_file_id": None,
            "buttons": [],
        }
        save_state()
        context.user_data.pop("admin_action", None)
        await update.message.reply_text(
            f"Вкладка создана: {title}\nSlug: `{slug}`\n\nТеперь через /admins можешь добавить текст, фото, sticker и кнопки."
        )
        return

    slug = context.user_data.get("section_slug")
    section = state["sections"].get(slug)
    if not section:
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        await update.message.reply_text("Эта вкладка уже не существует.")
        return

    if action == "section_text":
        text = (update.message.text or "").strip()
        if not text:
            await update.message.reply_text("Нужен текст одним сообщением.")
            return
        section["text"] = text
        save_state()
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        await update.message.reply_text(f"Текст вкладки «{section['title']}» обновлен.")
        return

    if action == "section_photo":
        if update.message.photo:
            section["photo_file_id"] = update.message.photo[-1].file_id
        elif (update.message.text or "").strip() == "-":
            section["photo_file_id"] = None
        else:
            await update.message.reply_text("Пришли фото или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        await update.message.reply_text(f"Фото вкладки «{section['title']}» обновлено.")
        return

    if action == "section_sticker":
        if update.message.sticker:
            section["sticker_file_id"] = update.message.sticker.file_id
        elif (update.message.text or "").strip() == "-":
            section["sticker_file_id"] = None
        else:
            await update.message.reply_text("Пришли sticker или `-`, чтобы убрать его.")
            return
        save_state()
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        await update.message.reply_text(f"Стикер вкладки «{section['title']}» обновлен.")
        return

    if action == "section_buttons":
        rows, errors = parse_buttons(update.message.text or "")
        if errors:
            await update.message.reply_text("Ошибки в кнопках:\n- " + "\n- ".join(errors))
            return
        section["buttons"] = rows
        save_state()
        context.user_data.pop("admin_action", None)
        context.user_data.pop("section_slug", None)
        await update.message.reply_text(f"Кнопки вкладки «{section['title']}» обновлены.")
        return


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Unhandled exception while processing update", exc_info=context.error)


def main() -> None:
    token = BOT_TOKEN.strip()
    if not token or token == "PASTE_YOUR_BOT_TOKEN_HERE":
        raise RuntimeError("Укажи BOT_TOKEN в telegram_post_bot.py")

    load_state()
    logger.info("Memory file: %s", STATE_FILE.resolve())

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("check", check_cmd))
    app.add_handler(CommandHandler("me", me_cmd))
    app.add_handler(CommandHandler("admins", admins))
    app.add_handler(CommandHandler("giveadmin", give_admin))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler((filters.TEXT | filters.PHOTO | filters.Sticker.ALL) & ~filters.COMMAND, handle_admin_input))
    app.add_error_handler(error_handler)

    logger.info("Bot started")
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()
