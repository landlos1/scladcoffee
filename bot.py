import asyncio
import json
import os
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.enums import ParseMode

# --- КОНФИГ ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
DATA_FILE = "coffee_data.json"
users_state = {}  # {user_id: {"action": "...", "coffee_id": 123, "field": "..."}}

# --- ХРАНИЛИЩЕ (JSON вместо БД) ---
def load_data():
    if not os.path.exists(DATA_FILE):
        return {"coffees": [], "next_id": 1}
    with open(DATA_FILE, "r") as f:
        return json.load(f)

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2, default=str, ensure_ascii=False)

# --- БИЗНЕС-ЛОГИКА ---
def add_coffee(data, name, screen, flavor, stock):
    coffee = {
        "id": data["next_id"],
        "name": name,
        "screen": screen,
        "flavor": flavor,
        "stock": stock,
        "arrival_date": datetime.now().isoformat(),
        "transactions": [{"type": "add", "amount": stock, "date": datetime.now().isoformat()}]
    }
    data["coffees"].append(coffee)
    data["next_id"] += 1
    save_data(data)
    return coffee

def roast_coffee(data, coffee_id, amount):
    for coffee in data["coffees"]:
        if coffee["id"] == coffee_id:
            if coffee["stock"] < amount:
                return False, None
            coffee["stock"] -= amount
            coffee["transactions"].append({"type": "roast", "amount": amount, "date": datetime.now().isoformat()})
            save_data(data)
            return True, coffee
    return False, None

def edit_coffee_field(data, coffee_id, field, value):
    for coffee in data["coffees"]:
        if coffee["id"] == coffee_id:
            if field == "name":
                coffee["name"] = value
            elif field == "screen":
                coffee["screen"] = value
            elif field == "flavor":
                coffee["flavor"] = value
            elif field == "add_stock":
                amount = float(value)
                coffee["stock"] += amount
                coffee["transactions"].append({"type": "add", "amount": amount, "date": datetime.now().isoformat()})
                coffee["arrival_date"] = datetime.now().isoformat()  # обновляем дату последнего пополнения
                save_data(data)
                return True, coffee, amount
            save_data(data)
            return True, coffee, None
    return False, None, None

def get_statistics(data):
    if not data["coffees"]:
        return None, None, 0, len(data["coffees"])
   
    # Самый расходуемый сорт
    most_roasted = None
    max_roasted = 0
    for coffee in data["coffees"]:
        total_roasted = sum(t["amount"] for t in coffee["transactions"] if t["type"] == "roast")
        if total_roasted > max_roasted:
            max_roasted = total_roasted
            most_roasted = coffee
   
    # Самый старый сорт на складе (с остатком > 0)
    oldest = None
    oldest_days = 0
    for coffee in data["coffees"]:
        if coffee["stock"] > 0:
            days = (datetime.now() - datetime.fromisoformat(coffee["arrival_date"])).days
            if days > oldest_days:
                oldest_days = days
                oldest = coffee
   
    total_stock = sum(c["stock"] for c in data["coffees"])
    return most_roasted, oldest, total_stock, len(data["coffees"])

# --- КЛАВИАТУРЫ (простые, без отдельного файла) ---
def get_coffee_keyboard(coffees, prefix):
    kb = []
    for c in coffees:
        kb.append([types.InlineKeyboardButton(text=f"{c['name']} ({c['stock']:.0f}г)", callback_data=f"{prefix}_{c['id']}")])
    kb.append([types.InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")])
    return types.InlineKeyboardMarkup(inline_keyboard=kb)

def get_edit_fields_keyboard():
    return types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="📝 Название", callback_data="edit_field_name")],
        [types.InlineKeyboardButton(text="📏 Скрин", callback_data="edit_field_screen")],
        [types.InlineKeyboardButton(text="👅 Вкусовой профиль", callback_data="edit_field_flavor")],
        [types.InlineKeyboardButton(text="➕ Добавить остаток", callback_data="edit_field_add_stock")],
        [types.InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")]
    ])

def format_coffee(coffee):
    days = (datetime.now() - datetime.fromisoformat(coffee["arrival_date"])).days
    return (f"☕ *{coffee['name']}*\n"
            f"📦 Остаток: `{coffee['stock']:.0f} г`\n"
            f"📏 Скрин: {coffee['screen'] or 'не указан'}\n"
            f"👅 Вкус: {coffee['flavor'] or 'не указан'}\n"
            f"📅 На складе: {days} дней\n")

# --- ХЕНДЛЕРЫ ---
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "👋 *Coffee Inventory Bot*\n\n"
        "📋 Команды:\n"
        "/add — добавить сорт\n"
        "/stock — остатки\n"
        "/roast — обжарка\n"
        "/edit — редактировать\n"
        "/stats — статистика\n"
        "/help — помощь",
        parse_mode=ParseMode.MARKDOWN
    )

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "📖 *Как пользоваться:*\n\n"
        "1️⃣ /add — добавить новый сорт кофе\n"
        "2️⃣ /roast — списать зерно на обжарку\n"
        "3️⃣ /edit — изменить характеристики или добавить партию\n"
        "4️⃣ /stats — посмотреть аналитику\n\n"
        "Все данные сохраняются автоматически.",
        parse_mode=ParseMode.MARKDOWN
    )

# --- ДОБАВЛЕНИЕ НОВОГО СОРТА ---
@dp.message(Command("add"))
async def add_start(message: Message):
    users_state[message.from_user.id] = {"action": "add_waiting_name"}
    await message.answer("Введите название сорта:")

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action") == "add_waiting_name")
async def add_name(message: Message):
    users_state[message.from_user.id]["name"] = message.text
    users_state[message.from_user.id]["action"] = "add_waiting_screen"
    await message.answer("Введите размер скрина (например: 15+, 14/16):")

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action") == "add_waiting_screen")
async def add_screen(message: Message):
    users_state[message.from_user.id]["screen"] = message.text
    users_state[message.from_user.id]["action"] = "add_waiting_flavor"
    await message.answer("Опишите вкусовой профиль (нотки, кислотность):")

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action") == "add_waiting_flavor")
async def add_flavor(message: Message):
    users_state[message.from_user.id]["flavor"] = message.text
    users_state[message.from_user.id]["action"] = "add_waiting_stock"
    await message.answer("Сколько грамм добавить на склад?")

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action") == "add_waiting_stock")
async def add_stock(message: Message):
    try:
        stock = float(message.text)
        if stock <= 0:
            raise ValueError
        data = load_data()
        user_data = users_state.pop(message.from_user.id)
        coffee = add_coffee(data, user_data["name"], user_data["screen"], user_data["flavor"], stock)
        await message.answer(f"✅ Сорт '{coffee['name']}' добавлен! {stock:.0f} г на складе.")
    except:
        await message.answer("❌ Ошибка! Введите положительное число.")

# --- ПРОСМОТР ОСТАТКОВ ---
@dp.message(Command("stock"))
async def stock(message: Message):
    data = load_data()
    if not data["coffees"]:
        await message.answer("📭 Склад пуст. Добавьте кофе через /add")
        return
   
    text = "📊 *Текущие остатки:*\n\n"
    total = 0
    for coffee in data["coffees"]:
        text += format_coffee(coffee) + "\n" + "─" * 30 + "\n"
        total += coffee["stock"]
   
    text += f"\n📦 *Общий вес:* {total:.0f} г ({total/1000:.2f} кг)"
    await message.answer(text, parse_mode=ParseMode.MARKDOWN)

# --- ОБЖАРКА (СПИСАНИЕ) ---
@dp.message(Command("roast"))
async def roast_start(message: Message):
    data = load_data()
    active = [c for c in data["coffees"] if c["stock"] > 0]
    if not active:
        await message.answer("❌ Нет зерна для обжарки.")
        return
    users_state[message.from_user.id] = {"action": "roast_waiting_id"}
    await message.answer("🔥 Выберите сорт для обжарки:", reply_markup=get_coffee_keyboard(active, "roast"))

@dp.callback_query(lambda c: c.data.startswith("roast_"))
async def roast_select(callback: CallbackQuery):
    coffee_id = int(callback.data.split("_")[1])
    users_state[callback.from_user.id] = {"action": "roast_waiting_amount", "coffee_id": coffee_id}
    await callback.message.answer("⚖️ Сколько грамм обжариваете?")
    await callback.answer()

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action") == "roast_waiting_amount")
async def roast_amount(message: Message):
    try:
        amount = float(message.text)
        if amount <= 0:
            raise ValueError
        user_state = users_state.pop(message.from_user.id)
        data = load_data()
        success, coffee = roast_coffee(data, user_state["coffee_id"], amount)
        if success:
            await message.answer(f"✅ *Обжарка завершена!*\n\n☕ {coffee['name']}\n🔥 Списано: {amount:.0f} г\n📦 Осталось: {coffee['stock']:.0f} г", parse_mode=ParseMode.MARKDOWN)
        else:
            await message.answer("❌ Недостаточно зерна!")
    except:
        await message.answer("❌ Ошибка! Введите положительное число.")

# --- РЕДАКТИРОВАНИЕ ---
@dp.message(Command("edit"))
async def edit_start(message: Message):
    data = load_data()
    if not data["coffees"]:
        await message.answer("❌ Нет сортов для редактирования.")
        return
    users_state[message.from_user.id] = {"action": "edit_select_coffee"}
    await message.answer("✏️ Выберите сорт для редактирования:", reply_markup=get_coffee_keyboard(data["coffees"], "edit"))

@dp.callback_query(lambda c: c.data.startswith("edit_") and not c.data.startswith("edit_field"))
async def edit_select_coffee(callback: CallbackQuery):
    if callback.data == "cancel":
        await callback.message.answer("❌ Редактирование отменено.")
        users_state.pop(callback.from_user.id, None)
        await callback.answer()
        return
   
    coffee_id = int(callback.data.split("_")[1])
    users_state[callback.from_user.id] = {"action": "edit_select_field", "coffee_id": coffee_id}
    await callback.message.answer("Что хотите изменить?", reply_markup=get_edit_fields_keyboard())
    await callback.answer()

@dp.callback_query(lambda c: c.data.startswith("edit_field_"))
async def edit_select_field(callback: CallbackQuery):
    field = callback.data.replace("edit_field_", "")
    if field == "cancel" or callback.data == "cancel":
        await callback.message.answer("❌ Редактирование отменено.")
        users_state.pop(callback.from_user.id, None)
        await callback.answer()
        return
   
    users_state[callback.from_user.id]["action"] = f"edit_waiting_{field}"
    users_state[callback.from_user.id]["field"] = field
   
    prompts = {
        "name": "📝 Введите новое название:",
        "screen": "📏 Введите новый размер скрина:",
        "flavor": "👅 Введите новый вкусовой профиль:",
        "add_stock": "➕ Введите количество грамм для добавления:"
    }
    await callback.message.answer(prompts[field])
    await callback.answer()

@dp.message(lambda msg: users_state.get(msg.from_user.id, {}).get("action", "").startswith("edit_waiting_"))
async def edit_save(message: Message):
    user_state = users_state.get(message.from_user.id)
    if not user_state:
        return
   
    field = user_state["field"]
    new_value = message.text.strip()
   
    try:
        data = load_data()
        success, coffee, added_amount = edit_coffee_field(data, user_state["coffee_id"], field, new_value)
       
        if not success:
            await message.answer("❌ Ошибка: сорт не найден.")
            users_state.pop(message.from_user.id, None)
            return
       
        if field == "add_stock":
            await message.answer(f"✅ Добавлено {added_amount:.0f} г. Теперь {coffee['stock']:.0f} г.")
        elif field == "name":
            await message.answer(f"✅ Название изменено на '{new_value}'")
        elif field == "screen":
            await message.answer(f"✅ Скрин изменен на '{new_value}'")
        elif field == "flavor":
            await message.answer(f"✅ Вкусовой профиль обновлен")
       
        users_state.pop(message.from_user.id, None)
    except ValueError:
        await message.answer("❌ Ошибка! Введите число для добавления остатка.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")
        users_state.pop(message.from_user.id, None)

# --- СТАТИСТИКА ---
@dp.message(Command("stats"))
async def stats(message: Message):
    data = load_data()
    most_roasted, oldest, total_stock, coffee_count = get_statistics(data)
   
    if coffee_count == 0:
        await message.answer("📭 Нет данных для статистики. Добавьте кофе через /add")
        return
   
    text = "📈 *Статистика склада:*\n\n"
    text += f"📊 *Всего сортов:* {coffee_count}\n"
    text += f"📦 *Общий вес:* {total_stock:.0f} г ({total_stock/1000:.2f} кг)\n\n"
   
    if most_roasted:
        total_roasted = sum(t["amount"] for t in most_roasted["transactions"] if t["type"] == "roast")
        text += f"🔥 *Самая расходуемая позиция:*\n{most_roasted['name']} (обжарено {total_roasted:.0f} г)\n\n"
    else:
        text += "🔥 *Самая расходуемая позиция:*\nНет данных об обжарке\n\n"
   
    if oldest:
        days = (datetime.now() - datetime.fromisoformat(oldest["arrival_date"])).days
        text += f"⏳ *Дольше всех лежит:*\n{oldest['name']} ({days} дней, {oldest['stock']:.0f} г)"
    else:
        text += "⏳ Нет сортов на складе."
   
    await message.answer(text, parse_mode=ParseMode.MARKDOWN)

# --- ОТМЕНА ---
@dp.callback_query(lambda c: c.data == "cancel")
async def cancel_callback(callback: CallbackQuery):
    await callback.message.answer("❌ Действие отменено.")
    users_state.pop(callback.from_user.id, None)
    await callback.answer()

# --- ЗАПУСК ---
async def main():
    print("🤖 Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main()) 
