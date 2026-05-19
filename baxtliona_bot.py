import asyncio
import logging
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
import httpx

# ===================== CONFIG =====================
BOT_TOKEN = "8796469379:AAF_8h5XeYkXMo3sVVrAScQKQbC7ubx3jUs"
ADMIN_ID = 782269942
CARD_NUMBER = "5614688713032109"
CARD_OWNER = "Abduhamidov Z."
PRICE = 19900
TRIAL_DAYS = 7
ANTHROPIC_API_KEY = "YOUR_ANTHROPIC_API_KEY"  # https://console.anthropic.com dan oling

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# ===================== VILOYATLAR =====================
VILOYATLAR = [
    "Toshkent shahri", "Toshkent viloyati", "Samarqand", "Buxoro",
    "Andijon", "Farg'ona", "Namangan", "Qashqadaryo", "Surxondaryo",
    "Xorazm", "Navoiy", "Sirdaryo", "Jizzax", "Qoraqalpog'iston"
]

# ===================== DATABASE =====================
def init_db():
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            ism_familiya TEXT,
            tugilgan_yil INTEGER,
            viloyat TEXT,
            tuman_shahar TEXT,
            holat TEXT DEFAULT 'homilador',
            oxirgi_hayz TEXT,
            registered_at TEXT,
            trial_start TEXT,
            is_premium INTEGER DEFAULT 0,
            premium_until TEXT,
            last_reminder TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            screenshot_file_id TEXT,
            status TEXT DEFAULT 'pending',
            sent_at TEXT,
            confirmed_at TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        keys = ["user_id","ism_familiya","tugilgan_yil","viloyat","tuman_shahar",
                "holat","oxirgi_hayz","registered_at","trial_start",
                "is_premium","premium_until","last_reminder"]
        return dict(zip(keys, row))
    return None

def save_user(data: dict):
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO users
        (user_id,ism_familiya,tugilgan_yil,viloyat,tuman_shahar,holat,
         oxirgi_hayz,registered_at,trial_start,is_premium,premium_until,last_reminder)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        data["user_id"], data.get("ism_familiya"), data.get("tugilgan_yil"),
        data.get("viloyat"), data.get("tuman_shahar"), data.get("holat","homilador"),
        data.get("oxirgi_hayz"), data.get("registered_at"), data.get("trial_start"),
        data.get("is_premium",0), data.get("premium_until"), data.get("last_reminder")
    ))
    conn.commit()
    conn.close()

def is_active(user):
    if not user:
        return False
    if user.get("is_premium") == 1:
        try:
            until = datetime.fromisoformat(user["premium_until"])
            return datetime.now() < until
        except:
            return False
    if user.get("trial_start"):
        try:
            trial_end = datetime.fromisoformat(user["trial_start"]) + timedelta(days=TRIAL_DAYS)
            return datetime.now() < trial_end
        except:
            return False
    return False

def trial_days_left(user):
    if not user or not user.get("trial_start"):
        return 0
    try:
        trial_end = datetime.fromisoformat(user["trial_start"]) + timedelta(days=TRIAL_DAYS)
        left = (trial_end - datetime.now()).days
        return max(0, left)
    except:
        return 0

def get_all_users():
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users")
    rows = c.fetchall()
    conn.close()
    keys = ["user_id","ism_familiya","tugilgan_yil","viloyat","tuman_shahar",
            "holat","oxirgi_hayz","registered_at","trial_start",
            "is_premium","premium_until","last_reminder"]
    return [dict(zip(keys, row)) for row in rows]

def get_stats():
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute("SELECT COUNT(*) FROM users"); total = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE DATE(registered_at)=?", (today,)); today_new = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE is_premium=1"); premium = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM payments WHERE status='pending'"); pending = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM payments WHERE status='confirmed'"); confirmed = c.fetchone()[0]
    conn.close()
    return {"total":total,"today_new":today_new,"premium":premium,"pending":pending,"confirmed":confirmed}

def add_payment(user_id, file_id):
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("INSERT INTO payments (user_id,screenshot_file_id,sent_at) VALUES (?,?,?)",
              (user_id, file_id, datetime.now().isoformat()))
    pay_id = c.lastrowid
    conn.commit()
    conn.close()
    return pay_id

def confirm_payment(pay_id):
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("SELECT user_id FROM payments WHERE id=?", (pay_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return None
    user_id = row[0]
    c.execute("UPDATE payments SET status='confirmed',confirmed_at=? WHERE id=?",
              (datetime.now().isoformat(), pay_id))
    premium_until = (datetime.now() + timedelta(days=30)).isoformat()
    c.execute("UPDATE users SET is_premium=1,premium_until=? WHERE user_id=?",
              (premium_until, user_id))
    conn.commit()
    conn.close()
    return user_id

def reject_payment(pay_id):
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("SELECT user_id FROM payments WHERE id=?", (pay_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return None
    user_id = row[0]
    c.execute("UPDATE payments SET status='rejected' WHERE id=?", (pay_id,))
    conn.commit()
    conn.close()
    return user_id

# ===================== PREGNANCY DATA =====================
WEEKS_DATA = {
    1:{"size":"Ko'rinmas (0.1mm)","weight":"—","info":"Urug'lanish sodir bo'ldi. Hujayra bo'linishi boshlandi."},
    2:{"size":"Ko'rinmas","weight":"—","info":"Embrion bachadonga o'rnashmoqda."},
    3:{"size":"Xashtak urug'i (1mm)","weight":"—","info":"Yurak, miya va orqa miya shakllanishi boshlandi."},
    4:{"size":"Mosh (2-4mm)","weight":"—","info":"Yurak urishni boshladi! Miya faol rivojlanmoqda."},
    5:{"size":"Kunjut urug'i (5mm)","weight":"~0.5g","info":"Qo'l va oyoq kurtaklari paydo bo'ldi."},
    6:{"size":"Nok urug'i (8mm)","weight":"~1g","info":"Barmoqlar shakllanmoqda. Ko'zlar rivojlanmoqda."},
    7:{"size":"Yong'oq (1.6cm)","weight":"~1.5g","info":"Teri, soch va tirnoqlar shakllanmoqda."},
    8:{"size":"Olcha (2.5cm)","weight":"~3g","info":"Barcha organlar mavjud. Harakatlanishni boshladi."},
    9:{"size":"Uzum (3cm)","weight":"~4g","info":"Tishlar kurtaklari paydo bo'ldi."},
    10:{"size":"Limon (4cm)","weight":"~7g","info":"Barmoq izlari shakllandi. Jins belgilanmoqda."},
    11:{"size":"Anjir (4.5cm)","weight":"~10g","info":"O'tkir hid sezish kuchaydi. Suyaklar qattiqlashmoqda."},
    12:{"size":"Lavlagi (6cm)","weight":"~14g","info":"Birinchi trimester tugadi! Xavf kamaydi."},
    13:{"size":"Shaftoli (7.5cm)","weight":"~23g","info":"Ikkinchi trimester boshlandi. Toksikoz kamayishi mumkin."},
    14:{"size":"Olma (8cm)","weight":"~43g","info":"Jinsiy a'zolar aniq ko'rinmoqda (UZI da)."},
    15:{"size":"Nok (10cm)","weight":"~70g","info":"Harakat sezila boshlaydi."},
    16:{"size":"Avokado (12cm)","weight":"~100g","info":"Ko'zlar yorug'likka sezgir. Quloqlar eshita boshladi."},
    17:{"size":"Tarvuz (13cm)","weight":"~140g","info":"Moy qatlami hosil bo'lmoqda. Harakat kuchliroq."},
    18:{"size":"Qo'ziqorin (14cm)","weight":"~190g","info":"UZI da jinsini ko'rish mumkin. Uyqu sikli bor."},
    19:{"size":"Mango (15cm)","weight":"~240g","info":"Teri qoplamoqda (verniks). Soch o'smoqda."},
    20:{"size":"Banan (16cm)","weight":"~300g","info":"Yarim yo'l! Kindik harakatlari seziladi."},
    21:{"size":"Sabzi (18cm)","weight":"~360g","info":"Qorin kattalashmoqda. Uxlash qiyinlashishi mumkin."},
    22:{"size":"Qovun (19cm)","weight":"~430g","info":"Ko'zlar ochib yumila oladi. Barmoqlar kuchliroq."},
    23:{"size":"Greypfrut (20cm)","weight":"~500g","info":"Eshitish to'liq rivojlandi. Musiqa eshiting!"},
    24:{"size":"Qovoq (22cm)","weight":"~600g","info":"Uchinchi trimester yaqinlashmoqda. O'pkalar rivojlanmoqda."},
    25:{"size":"Karam (23cm)","weight":"~660g","info":"Miya jadal rivojlanmoqda. Ko'proq uxlang."},
    26:{"size":"Bodring (25cm)","weight":"~760g","info":"Ko'zlar ochildi! Yorug'likka reaksiya beradi."},
    27:{"size":"Brokoli (27cm)","weight":"~875g","info":"Uchinchi trimester boshlandi! O'pkalar yetilmoqda."},
    28:{"size":"Katta brokoli (28cm)","weight":"~1kg","info":"Agar erta tug'ilsa, yashash imkoni bor."},
    29:{"size":"Ananas (30cm)","weight":"~1.2kg","info":"Ko'proq harakat. Tomir urishini sezasiz."},
    30:{"size":"Katta sabzi (32cm)","weight":"~1.4kg","info":"Bosh pastga qaray boshlaydi."},
    31:{"size":"Qovoqcha (33cm)","weight":"~1.6kg","info":"Ko'z qovoqlar to'liq. Teri yumshoqroq."},
    32:{"size":"Jizzax qovun (35cm)","weight":"~1.8kg","info":"Harakat kamayishi mumkin — joy kamaydi."},
    33:{"size":"Ananas (36cm)","weight":"~2kg","info":"Immunitet ona orqali o'tmoqda."},
    34:{"size":"Katta ananas (38cm)","weight":"~2.2kg","info":"O'pkalar deyarli tayyor. Kuvezi kerak bo'lmaydi."},
    35:{"size":"Yirik xarbuz (39cm)","weight":"~2.4kg","info":"Bosh pastga tushdi (odatda). Tug'ruq yaqin!"},
    36:{"size":"Katta tarvuz (40cm)","weight":"~2.7kg","info":"To'liq muddatga yaqin! Kasalxonaga tayyor bo'ling."},
    37:{"size":"Salat boshi (42cm)","weight":"~3kg","info":"To'liq muddat! Istalgan vaqt tug'ilishi mumkin."},
    38:{"size":"Pras-piyoz (43cm)","weight":"~3.1kg","info":"Tug'ruq belgilari: qorin pastga tushishi, suvlar ketishi."},
    39:{"size":"Qovoq (44cm)","weight":"~3.3kg","info":"Har kuni harakatni sanang — 10 ta/soat bo'lishi kerak."},
    40:{"size":"Tarvuz (45-51cm)","weight":"~3.4kg","info":"Tug'ruq kuni! Kasalxona sumkasi tayyor bo'lsin! 🎊"},
}

VITAMINS_TEXT = """💊 <b>Homiladorlikda zarur vitaminlar:</b>

🟢 <b>Folat kislotasi (B9)</b> — 400-800 mkg/kun
   Miya va orqa miyani himoya qiladi

🟡 <b>Temir</b> — 27 mg/kun
   Qon kamligini oldini oladi

🔵 <b>Kaltsiy</b> — 1000 mg/kun
   Suyak va tish uchun

🟠 <b>D vitamini</b> — 600-800 IU/kun
   Kaltsiy o'zlashtirishga yordam

🔴 <b>Omega-3 (DHA)</b> — 200 mg/kun
   Bola miyasi uchun muhim

🟣 <b>Yod</b> — 220 mkg/kun
   Qalqonsimon bez uchun

⚠️ <i>Har qanday vitamin ichishdan oldin shifokoringiz bilan maslahatlashing!</i>"""

HOSPITAL_TEXT = """🏥 <b>Shifokor ko'riklar jadvali:</b>

📅 <b>1-12 hafta (1-trimester)</b>
• 6-8 hafta — birinchi ko'rik, qon tahlili
• 10-13 hafta — UZI (o'lcham, yurak urishi)
• 11-13 hafta — biokimyoviy skrining

📅 <b>13-26 hafta (2-trimester)</b>
• 16-18 hafta — Alfa-fetoprotein tahlili
• 18-21 hafta — UZI (anatomik skrining)
• 24-26 hafta — qand diabeti testi

📅 <b>27-40 hafta (3-trimester)</b>
• Har 2 haftada ko'rik
• 36 haftadan — har hafta
• 32-34 hafta — UZI + KTG

⚠️ <i>Har qanday noqulaylikda kutmang — darhol shifokorga boring!</i>"""

# ===================== STATES =====================
class RegState(StatesGroup):
    ism = State()
    tugilgan_yil = State()
    viloyat = State()
    tuman = State()
    holat = State()
    oxirgi_hayz = State()

class PayState(StatesGroup):
    screenshot = State()

class AIState(StatesGroup):
    savol = State()

class AdminState(StatesGroup):
    xabar = State()

# ===================== KEYBOARDS =====================
def main_kb():
    b = ReplyKeyboardBuilder()
    b.add(KeyboardButton(text="🤰 Mening haftaligim"))
    b.add(KeyboardButton(text="🍎 Ovqatlanish"))
    b.add(KeyboardButton(text="💊 Vitaminlar"))
    b.add(KeyboardButton(text="🏥 Shifokor jadvali"))
    b.add(KeyboardButton(text="⚠️ Alomatlar"))
    b.add(KeyboardButton(text="🤖 AI Maslahat"))
    b.add(KeyboardButton(text="📚 Foydali ma'lumot"))
    b.add(KeyboardButton(text="💳 Obuna"))
    b.add(KeyboardButton(text="⚙️ Sozlamalar"))
    b.adjust(2)
    return b.as_markup(resize_keyboard=True)

def admin_kb():
    b = ReplyKeyboardBuilder()
    b.add(KeyboardButton(text="📊 Statistika"))
    b.add(KeyboardButton(text="👥 Foydalanuvchilar"))
    b.add(KeyboardButton(text="💰 To'lovlar"))
    b.add(KeyboardButton(text="📢 Xabar yuborish"))
    b.add(KeyboardButton(text="🏠 Asosiy menyu"))
    b.adjust(2)
    return b.as_markup(resize_keyboard=True)

def viloyat_kb():
    b = ReplyKeyboardBuilder()
    for v in VILOYATLAR:
        b.add(KeyboardButton(text=v))
    b.adjust(2)
    return b.as_markup(resize_keyboard=True)

def holat_kb():
    b = ReplyKeyboardBuilder()
    b.add(KeyboardButton(text="🤰 Homiladorman"))
    b.add(KeyboardButton(text="👶 Homiladorlikni rejalashtirmoqdaman"))
    b.adjust(1)
    return b.as_markup(resize_keyboard=True)

def back_kb():
    b = ReplyKeyboardBuilder()
    b.add(KeyboardButton(text="🔙 Orqaga"))
    return b.as_markup(resize_keyboard=True)

# ===================== HELPERS =====================
def get_week_from_date(date_str):
    if not date_str:
        return 0
    try:
        d = datetime.fromisoformat(date_str)
        diff = datetime.now() - d
        w = diff.days // 7 + 1
        return max(1, min(40, w))
    except:
        return 0

def get_trimester(week):
    if week <= 12: return "1-trimester (1-12 hafta)"
    elif week <= 26: return "2-trimester (13-26 hafta)"
    else: return "3-trimester (27-40 hafta)"

def get_due_date(date_str):
    if not date_str:
        return None
    try:
        d = datetime.fromisoformat(date_str)
        return d + timedelta(days=280)
    except:
        return None

def trial_status_text(user):
    if user.get("is_premium") == 1:
        try:
            until = datetime.fromisoformat(user["premium_until"])
            left = (until - datetime.now()).days
            return f"✅ Premium (yana {left} kun)"
        except:
            return "✅ Premium"
    left = trial_days_left(user)
    if left > 0:
        return f"🆓 Bepul sinov ({left} kun qoldi)"
    return "❌ Muddati tugagan"

async def check_access(message, user):
    if is_active(user):
        return True
    await message.answer(
        "⏰ <b>Bepul sinov muddatingiz tugadi!</b>\n\n"
        "Davom etish uchun obuna bo'ling.\n\n"
        f"💳 Oylik: <b>{PRICE:,} so'm</b>\n\n"
        "👉 /obuna",
        parse_mode="HTML",
        reply_markup=main_kb()
    )
    return False

# ===================== AI MASLAHAT =====================
async def ask_claude(question: str, user_week: int = 0) -> str:
    if user_week:
        context = f"Foydalanuvchi {user_week}-haftali homilador ayol."
    else:
        context = "Foydalanuvchi homiladorlikni rejalashtiryapti."
    system = (
        "Siz BaxtliOna — O'zbekiston homilador ayollar uchun AI yordamchisiz. "
        "Faqat o'zbek tilida javob bering. Qisqa (3-5 gap), aniq, ilmiy javob bering. "
        "Xavfli holatlarda shifokorga borish tavsiya qiling. "
        f"{context}"
    )
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json"
                },
                json={
                    "model": "claude-sonnet-4-20250514",
                    "max_tokens": 600,
                    "system": system,
                    "messages": [{"role": "user", "content": question}]
                }
            )
            data = resp.json()
            if "content" in data and data["content"]:
                return data["content"][0]["text"]
            return "Hozir javob berib bo'lmaydi. Keyinroq urinib ko'ring."
    except Exception as e:
        logging.error(f"AI xato: {e}")
        return "Hozir AI xizmat vaqtinchalik mavjud emas. Keyinroq urinib ko'ring. 🙏"

# ===================== START / RO'YXATDAN O'TISH =====================
@dp.message(CommandStart())
async def start_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    user = get_user(message.from_user.id)
    if user:
        days = trial_days_left(user)
        reminder = ""
        if not user.get("is_premium") and 0 < days <= 3:
            reminder = f"\n\n⚠️ Bepul foydalanishga <b>{days} kun</b> qoldi! /obuna"
        await message.answer(
            f"🌸 Xush kelibsiz, <b>{user['ism_familiya']}</b>!{reminder}\n\n"
            f"📊 Status: {trial_status_text(user)}\n\n"
            "Menyudan keraklisini tanlang:",
            parse_mode="HTML",
            reply_markup=main_kb()
        )
    else:
        await message.answer(
            "🌸 <b>BaxtliOna</b> botiga xush kelibsiz!\n\n"
            "Homilador ayollar uchun O'zbekistondagi birinchi AI-bot!\n\n"
            "✅ Haftalik bola rivojlanishi\n"
            "✅ Ovqatlanish va vitamin maslahati\n"
            "✅ AI yordamida 24/7 savol-javob\n"
            "✅ Shifokor ko'rik jadvali\n"
            "✅ Alomatlarni tekshirish\n\n"
            "🎁 <b>7 kun BEPUL!</b> Keyin oyiga 19,900 so'm.\n\n"
            "Boshlash uchun <b>ism va familiyangizni</b> kiriting:",
            parse_mode="HTML",
            reply_markup=types.ReplyKeyboardRemove()
        )
        await state.set_state(RegState.ism)

@dp.message(RegState.ism)
async def reg_ism(message: types.Message, state: FSMContext):
    ism = message.text.strip()
    if len(ism) < 3 or len(ism) > 60:
        await message.answer("❌ Ism va familiya 3-60 ta harfdan iborat bo'lishi kerak. Qaytadan kiriting:")
        return
    await state.update_data(ism_familiya=ism)
    await message.answer(
        f"Rahmat, <b>{ism}</b>! 👋\n\n"
        "📅 <b>Tug'ilgan yilingizni</b> kiriting:\n<i>Masalan: 1995</i>",
        parse_mode="HTML"
    )
    await state.set_state(RegState.tugilgan_yil)

@dp.message(RegState.tugilgan_yil)
async def reg_yil(message: types.Message, state: FSMContext):
    try:
        yil = int(message.text.strip())
        cur_year = datetime.now().year
        if yil < 1960 or yil > cur_year - 14:
            await message.answer(f"❌ Yil 1960-{cur_year-14} oralig'ida bo'lishi kerak. Qaytadan:")
            return
        await state.update_data(tugilgan_yil=yil)
        await message.answer(
            "📍 <b>Viloyatingizni tanlang:</b>",
            parse_mode="HTML",
            reply_markup=viloyat_kb()
        )
        await state.set_state(RegState.viloyat)
    except:
        await message.answer("❌ Faqat raqam kiriting. Masalan: 1995")

@dp.message(RegState.viloyat)
async def reg_viloyat(message: types.Message, state: FSMContext):
    if message.text not in VILOYATLAR:
        await message.answer("❌ Ro'yxatdan tanlang:", reply_markup=viloyat_kb())
        return
    await state.update_data(viloyat=message.text)
    await message.answer(
        "🏙️ <b>Tuman yoki shahar nomini yozing:</b>\n<i>Masalan: Yunusobod tumani</i>",
        parse_mode="HTML",
        reply_markup=types.ReplyKeyboardRemove()
    )
    await state.set_state(RegState.tuman)

@dp.message(RegState.tuman)
async def reg_tuman(message: types.Message, state: FSMContext):
    tuman = message.text.strip()
    if len(tuman) < 2:
        await message.answer("❌ To'liq nomini kiriting:")
        return
    await state.update_data(tuman_shahar=tuman)
    await message.answer(
        "🤰 <b>Hozirgi holatingiz qanday?</b>",
        parse_mode="HTML",
        reply_markup=holat_kb()
    )
    await state.set_state(RegState.holat)

@dp.message(RegState.holat)
async def reg_holat(message: types.Message, state: FSMContext):
    if message.text not in ["🤰 Homiladorman", "👶 Homiladorlikni rejalashtirmoqdaman"]:
        await message.answer("Iltimos, quyidagilardan birini tanlang:", reply_markup=holat_kb())
        return
    holat = "homilador" if "Homiladorman" in message.text else "rejalashtirilmoqda"
    await state.update_data(holat=holat)
    if holat == "homilador":
        await message.answer(
            "📅 <b>Oxirgi hayz kunini kiriting:</b>\n<i>Masalan: 15.01.2025</i>",
            parse_mode="HTML",
            reply_markup=types.ReplyKeyboardRemove()
        )
        await state.set_state(RegState.oxirgi_hayz)
    else:
        await finish_registration(message, state, holat="rejalashtirilmoqda", oxirgi_hayz=None)

@dp.message(RegState.oxirgi_hayz)
async def reg_hayz(message: types.Message, state: FSMContext):
    try:
        d = datetime.strptime(message.text.strip(), "%d.%m.%Y")
        if d > datetime.now():
            await message.answer("❌ Kelajakdagi sana kiritib bo'lmaydi. Qaytadan:")
            return
        if d < datetime.now() - timedelta(days=295):
            await message.answer("❌ 40 haftadan ko'p bo'lishi mumkin emas. Qaytadan:")
            return
        await finish_registration(message, state, holat="homilador", oxirgi_hayz=d.isoformat())
    except:
        await message.answer("❌ Format noto'g'ri. Shunday kiriting: <b>15.01.2025</b>", parse_mode="HTML")

async def finish_registration(message, state, holat, oxirgi_hayz):
    data = await state.get_data()
    await state.clear()
    now = datetime.now().isoformat()
    user_id = message.from_user.id
    week = get_week_from_date(oxirgi_hayz) if oxirgi_hayz else 0
    user_rec = {
        "user_id": user_id,
        "ism_familiya": data.get("ism_familiya",""),
        "tugilgan_yil": data.get("tugilgan_yil",0),
        "viloyat": data.get("viloyat",""),
        "tuman_shahar": data.get("tuman_shahar",""),
        "holat": holat,
        "oxirgi_hayz": oxirgi_hayz,
        "registered_at": now,
        "trial_start": now,
        "is_premium": 0,
        "premium_until": None,
        "last_reminder": None
    }
    save_user(user_rec)

    # Admin ga xabar
    try:
        await bot.send_message(
            ADMIN_ID,
            f"🆕 <b>Yangi foydalanuvchi!</b>\n\n"
            f"👤 Ism: {data.get('ism_familiya','')}\n"
            f"🎂 Tug'ilgan yil: {data.get('tugilgan_yil','')}\n"
            f"📍 Viloyat: {data.get('viloyat','')}\n"
            f"🏙️ Tuman/Shahar: {data.get('tuman_shahar','')}\n"
            f"💝 Holat: {'Homilador' if holat=='homilador' else 'Rejalashtirmoqda'}\n"
            f"🤰 Hafta: {week if week else '—'}\n"
            f"🆔 ID: {user_id}\n"
            f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}",
            parse_mode="HTML"
        )
    except Exception as e:
        logging.error(f"Admin xabar xato: {e}")

    if holat == "homilador" and week:
        due = get_due_date(oxirgi_hayz)
        due_str = due.strftime("%d.%m.%Y") if due else "—"
        await message.answer(
            f"🎉 <b>Tabriklaymiz, {data.get('ism_familiya','')}!</b>\n\n"
            f"🤰 Siz hozir <b>{week}-haftadasiz</b>\n"
            f"📌 {get_trimester(week)}\n"
            f"👶 Taxminiy tug'ruq: <b>{due_str}</b>\n\n"
            f"🎁 <b>7 kunlik bepul sinov boshlandi!</b>\n\n"
            "Menyudan keraklisini tanlang 👇",
            parse_mode="HTML",
            reply_markup=main_kb()
        )
    else:
        await message.answer(
            f"🎉 <b>Ro'yxatdan o'tdingiz, {data.get('ism_familiya','')}!</b>\n\n"
            f"🎁 <b>7 kunlik bepul sinov boshlandi!</b>\n\n"
            "Menyudan keraklisini tanlang 👇",
            parse_mode="HTML",
            reply_markup=main_kb()
        )

# ===================== ASOSIY FUNKSIYALAR =====================
@dp.message(F.text == "🤰 Mening haftaligim")
async def my_week(message: types.Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    if user["holat"] == "rejalashtirilmoqda" or not user.get("oxirgi_hayz"):
        await message.answer(
            "💝 Siz homiladorlikni rejalashtiryapsiz.\n"
            "Homilador bo'lganingizda /start bering va ma'lumotni yangilang.",
            reply_markup=main_kb()
        ); return
    week = get_week_from_date(user["oxirgi_hayz"])
    due = get_due_date(user["oxirgi_hayz"])
    days_left = max(0, (due - datetime.now()).days) if due else 0
    w = WEEKS_DATA.get(week, WEEKS_DATA[40])
    progress = min(week * 100 // 40, 100)
    bar = "🟩" * (progress // 10) + "⬜" * (10 - progress // 10)
    await message.answer(
        f"🤰 <b>{week}-HAFTA</b>\n{bar} {progress}%\n\n"
        f"📌 {get_trimester(week)}\n"
        f"📏 Bola kattaligi: <b>{w['size']}</b>\n"
        f"⚖️ Og'irligi: <b>{w['weight']}</b>\n\n"
        f"💡 <b>Bu hafta:</b>\n{w['info']}\n\n"
        f"👶 Tug'ruqqa: <b>{days_left} kun</b>\n"
        f"📅 Taxminiy sana: <b>{due.strftime('%d.%m.%Y') if due else '—'}</b>",
        parse_mode="HTML", reply_markup=main_kb()
    )

@dp.message(F.text == "🍎 Ovqatlanish")
async def ovqat(message: types.Message):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    week = get_week_from_date(user.get("oxirgi_hayz")) if user.get("oxirgi_hayz") else 0
    if week <= 12:
        tips = {"yeng":["Folat kislotasi (bodring, karam, tuxum)","Temir (jigar, go'sht, no'xat)","Kaltsiy (sut, kefir, tvorog)","Suv — kuniga 8-10 stakan"],"yemang":["Xom go'sht va baliq (sushi)","Pishirilmagan tuxum","Alkogol (mutlaqo)","Kofein ko'p (kofe, qora choy)"]}
        period = "1-12 hafta"
    elif week <= 26:
        tips = {"yeng":["Oqsil (tovuq, baliq, dukkaklilar)","Omega-3 (losos, sardina)","Magniy (banan, yong'oq)","Vitamin D (tuxum sarig'i, quyosh)"],"yemang":["Xom sut mahsulotlari","Kolbasa va sosiska","Juda sho'r ovqatlar","Shirali gazaklar"]}
        period = "13-26 hafta"
    else:
        tips = {"yeng":["Kichik-kichik, tez-tez ovqat","Kaliy (banan, kartoshka)","Probiotiklar (qatiq, kefir)","Kremniy (suli, arpa)"],"yemang":["Shish qiladigan ovqatlar (loviya)","Juda yog'li taomlar","Kofein ko'p","Tuzli sneklar"]}
        period = "27-40 hafta"
    yeng = "\n".join([f"✅ {t}" for t in tips["yeng"]])
    yemang = "\n".join([f"❌ {t}" for t in tips["yemang"]])
    await message.answer(
        f"🍎 <b>Ovqatlanish ({period})</b>\n\n<b>Yeng:</b>\n{yeng}\n\n<b>Yemaslik kerak:</b>\n{yemang}",
        parse_mode="HTML", reply_markup=main_kb()
    )

@dp.message(F.text == "💊 Vitaminlar")
async def vitaminlar(message: types.Message):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    await message.answer(VITAMINS_TEXT, parse_mode="HTML", reply_markup=main_kb())

@dp.message(F.text == "🏥 Shifokor jadvali")
async def shifokor(message: types.Message):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    await message.answer(HOSPITAL_TEXT, parse_mode="HTML", reply_markup=main_kb())

@dp.message(F.text == "⚠️ Alomatlar")
async def alomatlar(message: types.Message, state: FSMContext):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    await message.answer(
        "⚠️ <b>Alomatingizni yozing:</b>\n\n"
        "<i>Masalan: bosh og'riq, ko'ngil aynish, qorin og'riq, shish...</i>\n\n"
        "AI shifokor sifatida javob beradi:",
        parse_mode="HTML", reply_markup=back_kb()
    )
    await state.set_state(AIState.savol)
    await state.update_data(mode="alomat")

# ===================== AI MASLAHAT =====================
@dp.message(F.text == "🤖 AI Maslahat")
async def ai_maslahat(message: types.Message, state: FSMContext):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    await message.answer(
        "🤖 <b>AI Maslahat</b>\n\n"
        "Istalgan savolingizni yozing!\n"
        "<i>Homiladorlik, sog'liq, ovqatlanish, dori, bola rivojlanishi...</i>",
        parse_mode="HTML", reply_markup=back_kb()
    )
    await state.set_state(AIState.savol)
    await state.update_data(mode="ai")

@dp.message(AIState.savol)
async def handle_ai(message: types.Message, state: FSMContext):
    if message.text == "🔙 Orqaga":
        await state.clear()
        await message.answer("🏠 Asosiy menyu:", reply_markup=main_kb())
        return
    user = get_user(message.from_user.id)
    data = await state.get_data()
    mode = data.get("mode", "ai")
    week = get_week_from_date(user["oxirgi_hayz"]) if user and user.get("oxirgi_hayz") else 0
    wait_msg = await message.answer("🤖 <i>AI javob tayyorlanmoqda...</i>", parse_mode="HTML")
    if mode == "alomat":
        q = f"Homilador ayol ushbu alomatni sezmoqda: '{message.text}'. Bu xavfli yoki normalmi? Nima qilish kerak? Qisqa javob ber."
    else:
        q = message.text
    answer = await ask_claude(q, week)
    try:
        await wait_msg.delete()
    except:
        pass
    await state.clear()
    await message.answer(
        f"🤖 <b>AI Maslahat:</b>\n\n{answer}\n\n"
        f"<i>⚠️ Bu umumiy ma'lumot. Jiddiy holatlarda shifokorga murojaat qiling.</i>",
        parse_mode="HTML", reply_markup=main_kb()
    )

# ===================== FOYDALI MA'LUMOT =====================
@dp.message(F.text == "📚 Foydali ma'lumot")
async def foydali(message: types.Message):
    user = get_user(message.from_user.id)
    if not user: await message.answer("❗ Avval /start bering."); return
    if not await check_access(message, user): return
    b = InlineKeyboardBuilder()
    b.add(InlineKeyboardButton(text="😴 Uyqu", callback_data="info_uyqu"))
    b.add(InlineKeyboardButton(text="🏃 Mashq", callback_data="info_mashq"))
    b.add(InlineKeyboardButton(text="✈️ Sayohat", callback_data="info_sayohat"))
    b.add(InlineKeyboardButton(text="💆 Stress", callback_data="info_stress"))
    b.add(InlineKeyboardButton(text="🛁 Gigiena", callback_data="info_gigiena"))
    b.add(InlineKeyboardButton(text="👗 Kiyim", callback_data="info_kiyim"))
    b.adjust(2)
    await message.answer("📚 <b>Foydali ma'lumotlar:</b>\n\nQaysi mavzu?", parse_mode="HTML", reply_markup=b.as_markup())

@dp.callback_query(F.data.startswith("info_"))
async def info_cb(callback: types.CallbackQuery):
    t = callback.data.split("_")[1]
    texts = {
        "uyqu": "😴 <b>Uyqu</b>\n\n✅ Chap tomonda yonboshlab uxlang (jigar bosimini kamaytiradi)\n• Oyoq ostiga yostiq qo'ying\n• Homiladorlik yostig'i ishlating\n• Xona 18-20°C bo'lsin\n⏰ 8-9 soat + kunduz 30 daqiqa dam olish",
        "mashq": "🏃 <b>Mashq</b>\n\n✅ Mumkin:\n• Yurish (kuniga 30 daqiqa)\n• Suzish\n• Homiladorlik yogasi\n• Nafas mashqlari\n• Kegel mashqlari\n\n❌ Mumkin emas:\n• Qorinni siqadigan mashqlar\n• Yiqilish xavfli sport\n• Juda yuqori intensivlik",
        "sayohat": "✈️ <b>Sayohat</b>\n\n📅 Eng xavfsiz davr: 14-28 hafta\n\n✈️ Samolyot:\n• 36 haftadan keyin aksariyat aviakompaniyalar ruxsat bermaydi\n• Har soatda yuring, suv iching\n\n🚗 Mashina:\n• Har 2 soatda to'xtab yuring\n• Xavfsizlik kamarini to'g'ri taqing\n\n⚠️ Sayohatdan oldin shifokordan ruxsat oling!",
        "stress": "💆 <b>Stressni kamaytirish</b>\n\nStress bola rivojlanishiga ta'sir qiladi!\n\n✅ Yordam beradi:\n• Chuqur nafas mashqlari (4-7-8 usuli)\n• Meditatsiya (10 daqiqa/kun)\n• Tabiatda yurish\n• Yaqinlar bilan suhbat\n• Sevimli musiqa va kitob\n\n💝 Bolangiz sizning his-tuyg'ularingizni sezadi. Xursandchilik — eng yaxshi dori!",
        "gigiena": "🛁 <b>Gigiena</b>\n\n• Kunlik yuvinish (juda issiq vanna — yo'q!)\n• Tishlarni parvarishlang (gingivit xavfi bor)\n• Qulay, paxta kiyim\n• Qulay, tumshuqsiz poyabzal\n• Qo'lni tez-tez yuvish\n• Jamoat joylarida ehtiyot bo'ling",
        "kiyim": "👗 <b>Kiyim</b>\n\n• Keng va qulay kiyimlar\n• Tabiiy matolar (paxta, zig'ir)\n• Qulay tumshuqsiz, past tovonli poyabzal\n• Maxsus homiladorlik kiyimlari (bravissimo)\n• Qishda qoringa sovuq tegmasin\n• Tight (siquvchi) kiyimlar — yo'q!"
    }
    await callback.message.answer(texts.get(t, "—"), parse_mode="HTML")
    await callback.answer()

# ===================== OBUNA / TO'LOV =====================
@dp.message(F.text == "💳 Obuna")
@dp.message(Command("obuna"))
async def obuna_menu(message: types.Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("❗ Avval /start bering."); return
    status = trial_status_text(user)
    b = InlineKeyboardBuilder()
    b.add(InlineKeyboardButton(text="📸 To'lov screenshotini yuborish", callback_data="send_screenshot"))
    await message.answer(
        f"💳 <b>Obuna holati:</b> {status}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>BaxtliOna — Oylik obuna</b>\n"
        f"💰 Narxi: <b>{PRICE:,} so'm / oy</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"✅ Barcha funksiyalar:\n"
        f"• 🤰 Haftalik bola rivojlanishi\n"
        f"• 🤖 AI maslahat (cheksiz)\n"
        f"• 🍎 Ovqatlanish va vitamin\n"
        f"• 🏥 Shifokor jadvali\n"
        f"• ⚠️ Alomatlar tekshiruvi\n"
        f"• 📚 Foydali ma'lumotlar\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💳 <b>To'lov uchun kartaga o'tkazing:</b>\n"
        f"<code>{CARD_NUMBER}</code>\n"
        f"👤 <b>{CARD_OWNER}</b>\n"
        f"💰 Summa: <b>{PRICE:,} so'm</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"So'ng <b>screenshot yuboring</b> — 1-2 soat ichida aktivlanadi! ✅",
        parse_mode="HTML",
        reply_markup=b.as_markup()
    )

@dp.callback_query(F.data == "send_screenshot")
async def ask_screenshot(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📸 <b>To'lov screenshotini yuboring:</b>\n\n"
        "<i>Faqat rasm (photo) ko'rinishida yuboring</i>",
        parse_mode="HTML", reply_markup=back_kb()
    )
    await state.set_state(PayState.screenshot)
    await callback.answer()

@dp.message(PayState.screenshot, F.photo)
async def recv_screenshot(message: types.Message, state: FSMContext):
    user = get_user(message.from_user.id)
    file_id = message.photo[-1].file_id
    pay_id = add_payment(message.from_user.id, file_id)
    await state.clear()
    b = InlineKeyboardBuilder()
    b.add(InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"pay_ok_{pay_id}"))
    b.add(InlineKeyboardButton(text="❌ Rad etish", callback_data=f"pay_no_{pay_id}"))
    b.adjust(2)
    name = user['ism_familiya'] if user else "Noma'lum"
    viloyat = user.get('viloyat','—') if user else "—"
    try:
        await bot.send_photo(
            ADMIN_ID, file_id,
            caption=(
                f"💳 <b>Yangi to'lov so'rovi #{pay_id}</b>\n\n"
                f"👤 {name}\n"
                f"📍 {viloyat}\n"
                f"🆔 ID: {message.from_user.id}\n"
                f"💰 Summa: {PRICE:,} so'm\n"
                f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            ),
            parse_mode="HTML",
            reply_markup=b.as_markup()
        )
    except Exception as e:
        logging.error(f"Admin ga yuborishda xato: {e}")
    await message.answer(
        "✅ <b>Screenshotingiz qabul qilindi!</b>\n\n"
        "Admin tekshirib, 1-2 soat ichida obunangiz aktivlanadi.\n"
        "Sabr qiling! 🙏",
        parse_mode="HTML", reply_markup=main_kb()
    )

@dp.message(PayState.screenshot)
async def screenshot_not_photo(message: types.Message):
    await message.answer("❌ Iltimos, faqat <b>rasm (photo)</b> ko'rinishida yuboring.", parse_mode="HTML")

# ===================== ADMIN: TO'LOV TASDIQLASH =====================
@dp.callback_query(F.data.startswith("pay_ok_"))
async def pay_ok(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Ruxsat yo'q!"); return
    pay_id = int(callback.data.split("_")[2])
    user_id = confirm_payment(pay_id)
    if user_id:
        try:
            await bot.send_message(
                user_id,
                "🎉 <b>Tabriklaymiz! Obunangiz faollashtirildi!</b>\n\n"
                "✅ 30 kunlik Premium obuna boshlandi.\n"
                "Barcha imkoniyatlardan bemalol foydalaning! 💝\n\n"
                "Rahmat BaxtliOna'ni tanlaganingiz uchun! 🌸",
                parse_mode="HTML"
            )
        except:
            pass
        try:
            old_caption = callback.message.caption or ""
            await callback.message.edit_caption(
                old_caption + f"\n\n✅ TASDIQLANDI — {datetime.now().strftime('%d.%m.%Y %H:%M')}",
                reply_markup=None
            )
        except:
            pass
        await callback.answer("✅ Tasdiqlandi! Foydalanuvchiga xabar yuborildi.")
    else:
        await callback.answer("❌ Xato yuz berdi!")

@dp.callback_query(F.data.startswith("pay_no_"))
async def pay_no(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Ruxsat yo'q!"); return
    pay_id = int(callback.data.split("_")[2])
    user_id = reject_payment(pay_id)
    if user_id:
        try:
            await bot.send_message(
                user_id,
                "❌ <b>To'lovingiz tasdiqlanmadi.</b>\n\n"
                "Sabab: Screenshot aniq emas yoki to'lov topilmadi.\n\n"
                "Qayta urinib ko'ring: /obuna",
                parse_mode="HTML"
            )
        except:
            pass
        try:
            old_caption = callback.message.caption or ""
            await callback.message.edit_caption(
                old_caption + f"\n\n❌ RAD ETILDI — {datetime.now().strftime('%d.%m.%Y %H:%M')}",
                reply_markup=None
            )
        except:
            pass
        await callback.answer("❌ Rad etildi.")
    else:
        await callback.answer("❌ Xato!")

# ===================== SOZLAMALAR =====================
@dp.message(F.text == "⚙️ Sozlamalar")
async def sozlamalar(message: types.Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("❗ Avval /start bering."); return
    week = get_week_from_date(user.get("oxirgi_hayz")) if user.get("oxirgi_hayz") else "—"
    due = get_due_date(user.get("oxirgi_hayz")) if user.get("oxirgi_hayz") else None
    b = InlineKeyboardBuilder()
    b.add(InlineKeyboardButton(text="🔄 Ma'lumotni yangilash", callback_data="reset_user"))
    await message.answer(
        f"⚙️ <b>Sizning ma'lumotlaringiz:</b>\n\n"
        f"👤 Ism: <b>{user['ism_familiya']}</b>\n"
        f"🎂 Tug'ilgan yil: <b>{user['tugilgan_yil']}</b>\n"
        f"📍 Viloyat: <b>{user['viloyat']}</b>\n"
        f"🏙️ Tuman: <b>{user['tuman_shahar']}</b>\n"
        f"🤰 Hafta: <b>{week}</b>\n"
        f"👶 Tug'ruq: <b>{due.strftime('%d.%m.%Y') if due else '—'}</b>\n\n"
        f"📊 Status: {trial_status_text(user)}",
        parse_mode="HTML",
        reply_markup=b.as_markup()
    )

@dp.callback_query(F.data == "reset_user")
async def reset_user_cb(callback: types.CallbackQuery):
    conn = sqlite3.connect("baxtliona.db")
    conn.execute("DELETE FROM users WHERE user_id=?", (callback.from_user.id,))
    conn.commit()
    conn.close()
    await callback.message.answer("🔄 Ma'lumotlar o'chirildi.\n/start bering va qayta ro'yxatdan o'ting.")
    await callback.answer()

# ===================== ADMIN PANEL =====================
@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    await message.answer(
        "👑 <b>BaxtliOna — Admin Panel</b>\n\nQuyidagi menyudan foydalaning:",
        parse_mode="HTML", reply_markup=admin_kb()
    )

@dp.message(F.text == "📊 Statistika")
async def admin_stats(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    s = get_stats()
    await message.answer(
        f"📊 <b>Statistika</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{s['total']}</b>\n"
        f"🆕 Bugun yangi: <b>{s['today_new']}</b>\n"
        f"⭐ Premium: <b>{s['premium']}</b>\n"
        f"🆓 Oddiy/Trial: <b>{s['total'] - s['premium']}</b>\n\n"
        f"💳 To'lovlar:\n"
        f"  ⏳ Kutilmoqda: <b>{s['pending']}</b>\n"
        f"  ✅ Tasdiqlangan: <b>{s['confirmed']}</b>\n\n"
        f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        parse_mode="HTML", reply_markup=admin_kb()
    )

@dp.message(F.text == "👥 Foydalanuvchilar")
async def admin_users(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    users = get_all_users()
    if not users:
        await message.answer("Foydalanuvchilar yo'q.", reply_markup=admin_kb()); return
    text = f"👥 <b>So'nggi 15 foydalanuvchi ({len(users)} ta jami):</b>\n\n"
    for u in users[-15:]:
        week = get_week_from_date(u.get("oxirgi_hayz")) if u.get("oxirgi_hayz") else "—"
        icon = "⭐" if u.get("is_premium") else "🆓"
        text += f"{icon} {u['ism_familiya']} | {u.get('viloyat','—')} | {week}-hafta\n"
    await message.answer(text, parse_mode="HTML", reply_markup=admin_kb())

@dp.message(F.text == "💰 To'lovlar")
async def admin_payments(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    conn = sqlite3.connect("baxtliona.db")
    c = conn.cursor()
    c.execute("""
        SELECT p.id, u.ism_familiya, p.status, p.sent_at
        FROM payments p LEFT JOIN users u ON p.user_id=u.user_id
        ORDER BY p.id DESC LIMIT 15
    """)
    rows = c.fetchall()
    conn.close()
    if not rows:
        await message.answer("To'lovlar yo'q.", reply_markup=admin_kb()); return
    text = "💰 <b>So'nggi to'lovlar:</b>\n\n"
    for r in rows:
        icon = "✅" if r[2]=="confirmed" else "❌" if r[2]=="rejected" else "⏳"
        sana = r[3][:10] if r[3] else "—"
        nomalum = "Noma'lum"
        text += f"{icon} #{r[0]} | {r[1] or nomalum} | {sana}\n"
    await message.answer(text, parse_mode="HTML", reply_markup=admin_kb())

@dp.message(F.text == "📢 Xabar yuborish")
async def admin_broadcast_start(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID: return
    await message.answer(
        "📢 <b>Barcha foydalanuvchilarga yuboriladigan xabarni yozing:</b>\n\n"
        "<i>Yoki 🔙 Orqaga bosing</i>",
        parse_mode="HTML", reply_markup=back_kb()
    )
    await state.set_state(AdminState.xabar)

@dp.message(AdminState.xabar)
async def admin_broadcast_send(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID: return
    if message.text == "🔙 Orqaga":
        await state.clear()
        await message.answer("Admin panel:", reply_markup=admin_kb()); return
    users = get_all_users()
    sent = failed = 0
    for u in users:
        try:
            await bot.send_message(
                u["user_id"],
                f"📢 <b>BaxtliOna xabari:</b>\n\n{message.text}",
                parse_mode="HTML"
            )
            sent += 1
            await asyncio.sleep(0.05)
        except:
            failed += 1
    await state.clear()
    await message.answer(
        f"✅ Xabar yuborildi!\n✅ Yetib bordi: {sent}\n❌ Xato: {failed}",
        reply_markup=admin_kb()
    )

# ===================== UMUMIY HANDLERLAR =====================
@dp.message(F.text == "🏠 Asosiy menyu")
async def to_main(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 Asosiy menyu:", reply_markup=main_kb())

@dp.message(F.text == "🔙 Orqaga")
async def go_back(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 Asosiy menyu:", reply_markup=main_kb())

# ===================== KUNLIK ESLATMALAR =====================
async def send_reminders():
    """Bepul sinov tugayotganlarga kunlik eslatma"""
    await asyncio.sleep(10)  # bot ishga tushgandan keyin kuting
    while True:
        try:
            users = get_all_users()
            today = datetime.now().strftime("%Y-%m-%d")
            for u in users:
                if u.get("is_premium") == 1:
                    continue
                if not u.get("trial_start"):
                    continue
                if u.get("last_reminder") == today:
                    continue
                left = trial_days_left(u)
                user_id = u["user_id"]
                if left in [6, 5, 4, 3, 2, 1]:
                    try:
                        await bot.send_message(
                            user_id,
                            f"⏰ <b>BaxtliOna eslatmasi!</b>\n\n"
                            f"Bepul foydalanishga <b>{left} kun</b> qoldi!\n\n"
                            f"Uzluksiz foydalanish uchun obuna bo'ling:\n"
                            f"💳 Oyiga faqat <b>19,900 so'm</b>\n\n"
                            f"👉 /obuna",
                            parse_mode="HTML"
                        )
                        conn = sqlite3.connect("baxtliona.db")
                        conn.execute("UPDATE users SET last_reminder=? WHERE user_id=?", (today, user_id))
                        conn.commit()
                        conn.close()
                        await asyncio.sleep(0.1)
                    except Exception as e:
                        logging.error(f"Reminder xato {user_id}: {e}")
                elif left == 0:
                    try:
                        await bot.send_message(
                            user_id,
                            f"⛔ <b>Bepul sinov muddati tugadi!</b>\n\n"
                            f"BaxtliOna'dan foydalanishni davom ettirish uchun obuna bo'ling:\n"
                            f"💳 <b>19,900 so'm / oy</b>\n\n"
                            f"👉 /obuna",
                            parse_mode="HTML"
                        )
                        conn = sqlite3.connect("baxtliona.db")
                        conn.execute("UPDATE users SET last_reminder=? WHERE user_id=?", (today, user_id))
                        conn.commit()
                        conn.close()
                        await asyncio.sleep(0.1)
                    except Exception as e:
                        logging.error(f"Reminder xato {user_id}: {e}")
        except Exception as e:
            logging.error(f"Reminder loop xato: {e}")
        await asyncio.sleep(3600)  # Har soatda tekshir

# ===================== MAIN =====================
async def main():
    init_db()
    logging.info("🌸 BaxtliOna bot ishga tushdi!")
    asyncio.create_task(send_reminders())
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())
