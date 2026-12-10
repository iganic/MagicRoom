"""Памятки клиенту: шаблоны и выдача (PDF / Word / текст)."""
from datetime import date

import core
from core import _lock, db, new_id, next_rev, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS memos (
    id TEXT PRIMARY KEY, title TEXT DEFAULT '', body TEXT DEFAULT '', sort INTEGER DEFAULT 0,
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
"""

STARTER = {
    "ru": [
        ("После чистки", """{имя}, спасибо за доверие.

Чтобы результат закрепился, первые три дня после чистки:
— пейте больше чистой воды, лучше тёплой;
— не рассказывайте о сеансе посторонним;
— ничего не берите и не давайте в долг;
— по возможности избегайте ссор, шумных компаний и алкоголя;
— вечером умывайтесь прохладной водой и мысленно отпускайте прожитый день.

В первые дни может быть сонливость, слабость или перепады настроения — так уходит лишнее. Больше отдыхайте и бывайте на свежем воздухе.
Если почувствуете себя плохо физически — обязательно обратитесь к врачу.

Дата сеанса: {дата}
Следующая встреча: {повтор}"""),
        ("После расклада", """{имя}, это памятка к раскладу от {дата}.

Карты показывают тенденции, а не приговор — многое зависит от ваших решений.
— Запишите главное из расклада, пока свежо в памяти.
— Не задавайте тот же вопрос повторно в ближайший месяц: ответ не изменится, а картина только запутается.
— Обращайте внимание на знаки и совпадения в ближайшие недели.

Если ситуация изменится, можно сделать уточняющий расклад.
Следующая встреча: {повтор}"""),
        ("Оберег и защита", """{имя}, ваш оберег готов ({дата}).

— Носите его при себе или держите там, где проводите больше всего времени.
— Не давайте его в чужие руки и не показывайте посторонним.
— Раз в месяц, на растущую луну, подержите оберег в ладонях и мысленно обновите своё намерение.
— Если оберег потерялся, порвался или потемнел — значит, он принял удар на себя. Не расстраивайтесь, просто напишите мне.

Повторная настройка: {повтор}"""),
    ],
    "uk": [
        ("Після чистки", """{ім'я}, дякую за довіру.

Щоб результат закріпився, перші три дні після чистки:
— пийте більше чистої води, краще теплої;
— не розповідайте про сеанс стороннім;
— нічого не беріть і не давайте в борг;
— по можливості уникайте сварок, галасливих компаній і алкоголю;
— увечері вмивайтеся прохолодною водою й подумки відпускайте прожитий день.

У перші дні може бути сонливість, слабкість або перепади настрою — так іде зайве. Більше відпочивайте й бувайте на свіжому повітрі.
Якщо фізично почуватиметеся погано — обов'язково зверніться до лікаря.

Дата сеансу: {дата}
Наступна зустріч: {повтор}"""),
        ("Після розкладу", """{ім'я}, це пам'ятка до розкладу від {дата}.

Карти показують тенденції, а не вирок — багато що залежить від ваших рішень.
— Запишіть головне з розкладу, поки свіже в пам'яті.
— Не ставте те саме питання повторно найближчий місяць: відповідь не зміниться, а картина лише заплутається.
— Звертайте увагу на знаки й збіги найближчими тижнями.

Якщо ситуація зміниться, можна зробити уточнювальний розклад.
Наступна зустріч: {повтор}"""),
        ("Оберіг і захист", """{ім'я}, ваш оберіг готовий ({дата}).

— Носіть його при собі або тримайте там, де проводите найбільше часу.
— Не давайте його в чужі руки й не показуйте стороннім.
— Раз на місяць, на зростаючий місяць, потримайте оберіг у долонях і подумки оновіть свій намір.
— Якщо оберіг загубився, порвався чи потемнів — значить, він прийняв удар на себе. Не засмучуйтеся, просто напишіть мені.

Повторне налаштування: {повтор}"""),
    ],
    "en": [
        ("After a cleansing", """{name}, thank you for your trust.

To let the result settle, for the first three days after the cleansing:
— drink plenty of clean water, preferably warm;
— don't tell outsiders about the session;
— don't lend or borrow anything;
— avoid quarrels, noisy company and alcohol where you can;
— in the evening wash your face with cool water and let the day go.

Some sleepiness, weakness or mood swings in the first days are normal — that is the excess leaving. Rest and spend time outdoors.
If you feel physically unwell, be sure to see a doctor.

Session date: {date}
Next meeting: {next}"""),
        ("After a reading", """{name}, this is a note for your reading of {date}.

Cards show tendencies, not a verdict — much depends on your choices.
— Write down the key points while they are fresh.
— Don't ask the same question again within a month: the answer won't change, the picture will only get muddled.
— Notice signs and coincidences over the coming weeks.

If things change, we can do a follow-up reading.
Next meeting: {next}"""),
        ("Amulet and protection", """{name}, your amulet is ready ({date}).

— Carry it with you or keep it where you spend most of your time.
— Don't let others handle it or show it to strangers.
— Once a month, on the waxing moon, hold it in your palms and renew your intention.
— If it gets lost, torn or darkens, it has taken a blow for you. Don't worry — just write to me.

Re-tuning: {next}"""),
    ],
}

NO_NEXT = {"ru": "по договорённости", "uk": "за домовленістю", "en": "as agreed"}


def init():
    with _lock:
        db().executescript(SCHEMA)
        db().commit()
    if not core.meta_get("memos_seeded"):
        lang = core.settings()["lang"]
        for i, (title, body) in enumerate(STARTER.get(lang, STARTER["ru"])):
            save({"title": title, "body": body, "sort": i})
        core.meta_set("memos_seeded", True)


def list_memos():
    return [dict(r) for r in db().execute(
        "SELECT id, title, body, sort, updated_at FROM memos WHERE deleted=0 ORDER BY sort, title COLLATE NOCASE")]


def save(data):
    with _lock:
        mid = data.get("id") or new_id()
        exists = db().execute("SELECT 1 FROM memos WHERE id=?", (mid,)).fetchone()
        if exists:
            db().execute("UPDATE memos SET title=?, body=?, updated_at=?, rev=? WHERE id=?",
                         (data.get("title", ""), data.get("body", ""), now(), next_rev(), mid))
        else:
            sort = data.get("sort")
            if sort is None:
                sort = (db().execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM memos").fetchone()[0])
            db().execute("INSERT INTO memos(id, title, body, sort, created_at, updated_at, rev) VALUES(?,?,?,?,?,?,?)",
                         (mid, data.get("title", ""), data.get("body", ""), sort, now(), now(), next_rev()))
        db().commit()
        return mid


def delete(mid):
    with _lock:
        db().execute("UPDATE memos SET deleted=1, updated_at=?, rev=? WHERE id=?", (now(), next_rev(), mid))
        db().commit()


def fill(body, name="", day="", nxt=""):
    """Подставляет имя клиента и даты в шаблон."""
    lang = core.settings()["lang"]
    def fmt(iso):
        try:
            d = date.fromisoformat(iso[:10])
            return d.strftime("%d.%m.%Y")
        except (ValueError, TypeError):
            return iso or ""
    nx = fmt(nxt) if nxt else NO_NEXT.get(lang, NO_NEXT["ru"])
    for k, v in (("{имя}", name), ("{ім'я}", name), ("{name}", name),
                 ("{дата}", fmt(day)), ("{date}", fmt(day)),
                 ("{повтор}", nx), ("{next}", nx)):
        body = body.replace(k, v)
    return body
