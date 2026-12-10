"""Лунный календарь: фаза, лунный день, знак зодиака — всё считается на компьютере, без интернета."""
import math
from datetime import date, datetime, timedelta

import ephem

SIGNS = ["aries", "taurus", "gemini", "cancer", "leo", "virgo",
         "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces"]

CITIES = {  # название: (широта, долгота)
    "Кривой Рог": (47.91, 33.39), "Киев": (50.45, 30.52), "Харьков": (49.99, 36.23),
    "Одесса": (46.48, 30.73), "Днепр": (48.46, 35.05), "Запорожье": (47.84, 35.14),
    "Львов": (49.84, 24.03), "Николаев": (46.97, 31.99), "Полтава": (49.59, 34.55),
    "Винница": (49.23, 28.47), "Херсон": (46.64, 32.61), "Черкассы": (49.44, 32.06),
    "Житомир": (50.25, 28.66), "Сумы": (50.91, 34.80), "Чернигов": (51.50, 31.29),
    "Ивано-Франковск": (48.92, 24.71), "Тернополь": (49.55, 25.59), "Ужгород": (48.62, 22.29),
    "Луцк": (50.75, 25.33), "Ровно": (50.62, 26.25), "Хмельницкий": (49.42, 26.99),
    "Черновцы": (48.29, 25.94), "Кропивницкий": (48.51, 32.26), "Варшава": (52.23, 21.01),
    "Кишинёв": (47.01, 28.86), "Минск": (53.90, 27.56), "Москва": (55.76, 37.62),
    "Берлин": (52.52, 13.40), "Прага": (50.08, 14.44), "Вильнюс": (54.69, 25.28),
    "Рига": (56.95, 24.11), "Таллин": (59.44, 24.75), "Алматы": (43.24, 76.89),
    "Тбилиси": (41.72, 44.79), "Лондон": (51.51, -0.13), "Нью-Йорк": (40.71, -74.01),
}
# названия городов на украинском и английском (ключ — русское название, оно хранится в настройках)
CITY_NAMES = {
    "Кривой Рог": ("Кривий Ріг", "Kryvyi Rih"), "Киев": ("Київ", "Kyiv"), "Харьков": ("Харків", "Kharkiv"),
    "Одесса": ("Одеса", "Odesa"), "Днепр": ("Дніпро", "Dnipro"), "Запорожье": ("Запоріжжя", "Zaporizhzhia"),
    "Львов": ("Львів", "Lviv"), "Николаев": ("Миколаїв", "Mykolaiv"), "Полтава": ("Полтава", "Poltava"),
    "Винница": ("Вінниця", "Vinnytsia"), "Херсон": ("Херсон", "Kherson"), "Черкассы": ("Черкаси", "Cherkasy"),
    "Житомир": ("Житомир", "Zhytomyr"), "Сумы": ("Суми", "Sumy"), "Чернигов": ("Чернігів", "Chernihiv"),
    "Ивано-Франковск": ("Івано-Франківськ", "Ivano-Frankivsk"), "Тернополь": ("Тернопіль", "Ternopil"),
    "Ужгород": ("Ужгород", "Uzhhorod"), "Луцк": ("Луцьк", "Lutsk"), "Ровно": ("Рівне", "Rivne"),
    "Хмельницкий": ("Хмельницький", "Khmelnytskyi"), "Черновцы": ("Чернівці", "Chernivtsi"),
    "Кропивницкий": ("Кропивницький", "Kropyvnytskyi"), "Варшава": ("Варшава", "Warsaw"),
    "Кишинёв": ("Кишинів", "Chisinau"), "Минск": ("Мінськ", "Minsk"), "Москва": ("Москва", "Moscow"),
    "Берлин": ("Берлін", "Berlin"), "Прага": ("Прага", "Prague"), "Вильнюс": ("Вільнюс", "Vilnius"),
    "Рига": ("Рига", "Riga"), "Таллин": ("Таллінн", "Tallinn"), "Алматы": ("Алмати", "Almaty"),
    "Тбилиси": ("Тбілісі", "Tbilisi"), "Лондон": ("Лондон", "London"), "Нью-Йорк": ("Нью-Йорк", "New York"),
}


def city_name(key, lang):
    names = CITY_NAMES.get(key)
    if not names or lang == "ru":
        return key
    return names[0] if lang == "uk" else names[1]


def find_city(name):
    """Город по названию на любом из трёх языков → (широта, долгота) или None."""
    n = (name or "").strip().lower()
    if not n:
        return None
    for key, (uk, en) in CITY_NAMES.items():
        if n in (key.lower(), uk.lower(), en.lower()):
            return CITIES[key]
    return None


DEFAULT_CITY = "Кривой Рог"
DEFAULT_LAT, DEFAULT_LON = CITIES[DEFAULT_CITY]


def _local(d):
    return ephem.localtime(ephem.Date(d)).replace(microsecond=0)


def _observer(lat, lon):
    o = ephem.Observer()
    o.lat, o.lon = str(lat), str(lon)
    o.elevation = 100
    o.pressure = 0          # без рефракции по атмосфере — стабильнее
    o.horizon = "-0:34"
    return o


def sign_at(d):
    m = ephem.Moon(ephem.Date(d))
    lon = math.degrees(float(ephem.Ecliptic(m, epoch=ephem.Date(d)).lon)) % 360
    return int(lon // 30), lon


def _sign_change_after(d):
    """Когда Луна перейдёт в следующий знак."""
    s0, _ = sign_at(d)
    lo, hi = float(d), float(d) + 3.0
    step = float(d)
    while step < hi:
        step += 0.25
        if sign_at(step)[0] != s0:
            hi = step
            break
        lo = step
    for _ in range(30):
        mid = (lo + hi) / 2
        if sign_at(mid)[0] == s0:
            lo = mid
        else:
            hi = mid
    return hi


def _rises(lat, lon, start, end):
    o = _observer(lat, lon)
    o.date = start
    out = []
    for _ in range(40):
        try:
            r = o.next_rising(ephem.Moon())
        except (ephem.AlwaysUpError, ephem.NeverUpError):
            o.date = ephem.Date(o.date + 1)
            continue
        if r > end:
            break
        out.append(float(r))
        o.date = ephem.Date(r + ephem.minute * 10)
    return out


def lunar_day(d, lat, lon):
    """Лунный день по традиции: 1-й — от новолуния до первого восхода Луны, дальше от восхода до восхода."""
    d = ephem.Date(d)
    new = ephem.previous_new_moon(d)
    nxt = ephem.next_new_moon(d)
    rises = _rises(lat, lon, new, ephem.Date(d + 2))
    before = [r for r in rises if r <= d]
    after = [r for r in rises if r > d]
    num = 1 + len(before)
    start = before[-1] if before else float(new)
    end = after[0] if after else float(nxt)
    end = min(end, float(nxt))
    return num, start, end


EVENTS = [("new", ephem.next_new_moon, ephem.previous_new_moon),
          ("first_quarter", ephem.next_first_quarter_moon, ephem.previous_first_quarter_moon),
          ("full", ephem.next_full_moon, ephem.previous_full_moon),
          ("last_quarter", ephem.next_last_quarter_moon, ephem.previous_last_quarter_moon)]


def phase_key(d):
    d = ephem.Date(d)
    for key, nx, pv in EVENTS:
        if abs(float(nx(d)) - float(d)) < 0.75 or abs(float(d) - float(pv(d))) < 0.75:
            return key
    illum = ephem.Moon(d).phase
    waxing = ephem.Moon(ephem.Date(d + 0.25)).phase > illum
    if waxing:
        return "waxing_crescent" if illum < 50 else "waxing_gibbous"
    return "waning_gibbous" if illum >= 50 else "waning_crescent"


def info(lat, lon, when=None):
    when = when or datetime.now().astimezone()
    d = ephem.Date(when.astimezone().utctimetuple()[:6])
    illum = ephem.Moon(d).phase
    waxing = ephem.Moon(ephem.Date(d + 0.25)).phase > illum
    num, start, end = lunar_day(d, lat, lon)
    sign, _ = sign_at(d)
    change = _sign_change_after(d)
    new_prev = ephem.previous_new_moon(d)
    return {
        "illum": round(illum, 1), "waxing": waxing, "phase": phase_key(d),
        "age": round(float(d) - float(new_prev), 1),
        "lunar_day": num, "day_start": _local(start).isoformat(), "day_end": _local(end).isoformat(),
        "sign": SIGNS[sign], "sign_until": _local(change).isoformat(), "next_sign": SIGNS[(sign + 1) % 12],
        "next_new": _local(ephem.next_new_moon(d)).isoformat(),
        "next_full": _local(ephem.next_full_moon(d)).isoformat(),
        "prev_new": _local(new_prev).isoformat(),
    }


def month(lat, lon, year, mon):
    """Календарь на месяц: по каждому дню — фаза, лунный день и знак (на полдень) и события."""
    first = date(year, mon, 1)
    nxt = date(year + (mon == 12), mon % 12 + 1, 1)
    days = []
    start = ephem.Date(datetime(year, mon, 1).astimezone().utctimetuple()[:6])
    stop = ephem.Date(datetime(nxt.year, nxt.month, 1).astimezone().utctimetuple()[:6])
    events = {}
    for key, nx, _ in EVENTS:
        t = ephem.Date(start - 0.01)
        while True:
            t = nx(t)
            if t >= stop:
                break
            loc = _local(t)
            events.setdefault(loc.date().isoformat(), []).append({"key": key, "time": loc.strftime("%H:%M")})
            t = ephem.Date(t + 1)
    # восходы Луны за месяц — смены лунных дней
    rises = _rises(lat, lon, ephem.Date(start - 1), ephem.Date(stop + 1))
    rise_by_day = {}
    for r in rises:
        rise_by_day.setdefault(_local(r).date().isoformat(), _local(r).strftime("%H:%M"))
    day = first
    while day < nxt:
        noon = datetime(day.year, day.month, day.day, 12)
        dn = ephem.Date(noon.astimezone().utctimetuple()[:6])
        illum = ephem.Moon(dn).phase
        num, _, _ = lunar_day(dn, lat, lon)
        days.append({
            "date": day.isoformat(), "illum": round(illum, 1),
            "waxing": ephem.Moon(ephem.Date(dn + 0.25)).phase > illum,
            "lunar_day": num, "sign": SIGNS[sign_at(dn)[0]],
            "rise": rise_by_day.get(day.isoformat(), ""),
            "events": events.get(day.isoformat(), []),
        })
        day += timedelta(days=1)
    return days


def windows(kind, start=None, count=2):
    """Ближайшие подходящие периоды для работы «на растущую / убывающую луну, полнолуние, новолуние».
    Возвращает [{from, to, best}] — даты ISO; best — самый сильный день."""
    start = start or date.today()
    t = ephem.Date(datetime(start.year, start.month, start.day).astimezone().utctimetuple()[:6])
    # смены фаз с запасом назад, чтобы поймать уже идущий период
    news, fulls = [], []
    p = ephem.previous_new_moon(t)
    for _ in range(count + 3):
        news.append(_local(p).date())
        p = ephem.next_new_moon(ephem.Date(p + 1))
    p = ephem.previous_full_moon(t)
    for _ in range(count + 3):
        fulls.append(_local(p).date())
        p = ephem.next_full_moon(ephem.Date(p + 1))
    out = []
    if kind in ("waxing", "waning"):
        a_list, b_list = (news, fulls) if kind == "waxing" else (fulls, news)
        for a in a_list:
            b = next((x for x in b_list if x > a), None)
            if not b:
                continue
            frm, to = a + timedelta(days=1), b - timedelta(days=1)
            if to < start:
                continue
            frm = max(frm, start)
            mid = a + (b - a) / 2
            best = max(frm, min(to, mid))
            out.append({"from": frm.isoformat(), "to": to.isoformat(), "best": best.isoformat()})
    else:
        for d in (fulls if kind == "full" else news):
            if d + timedelta(days=1) < start:
                continue
            frm, to = max(start, d - timedelta(days=1)), d + timedelta(days=1)
            out.append({"from": frm.isoformat(), "to": to.isoformat(), "best": max(start, d).isoformat()})
    out.sort(key=lambda x: x["from"])
    return out[:count]


ANIMALS = ["rat", "ox", "tiger", "rabbit", "dragon", "snake", "horse", "goat", "monkey", "rooster", "dog", "pig"]
ELEMENTS = ["wood", "wood", "fire", "fire", "earth", "earth", "metal", "metal", "water", "water"]


def _chinese_new_year(y):
    """Китайский Новый год — второе новолуние после зимнего солнцестояния (по времени Пекина)."""
    sol = ephem.next_solstice(ephem.Date(f"{y - 1}/12/1"))
    nm = ephem.next_new_moon(ephem.next_new_moon(sol) + 1)
    return (ephem.Date(nm + 8 * ephem.hour)).datetime().date()


def destiny_number(d):
    """Число судьбы: сумма цифр даты рождения до одной цифры (11, 22 и 33 — «мастер-числа», не сворачиваются)."""
    n = sum(int(c) for c in d.strftime("%d%m%Y"))
    while n > 9 and n not in (11, 22, 33):
        n = sum(int(c) for c in str(n))
    return n


def natal(birth_date, birth_time="", lat=None, lon=None):
    """Данные по рождению: Солнце и Луна в знаках, лунный день, фаза, число судьбы, восточный год."""
    d = date.fromisoformat(birth_date[:10])
    has_time = bool(birth_time)
    hh, mm = (int(x) for x in (birth_time or "12:00").split(":")[:2])
    local = datetime(d.year, d.month, d.day, hh, mm)
    dt = ephem.Date(local.astimezone().utctimetuple()[:6])
    sun = ephem.Sun(dt)
    sun_lon = math.degrees(float(ephem.Ecliptic(sun, epoch=dt).lon)) % 360
    moon_sign, moon_lon = sign_at(dt)
    lat = DEFAULT_LAT if lat is None else lat
    lon = DEFAULT_LON if lon is None else lon
    try:
        lday = lunar_day(dt, lat, lon)[0]
    except Exception:
        lday = None
    illum = ephem.Moon(dt).phase
    waxing = ephem.Moon(ephem.Date(dt + 0.25)).phase > illum
    cny = _chinese_new_year(d.year)
    cy = d.year if d >= cny else d.year - 1
    # знак Луны меняется раз в ~2,5 дня: без времени рождения — проверяем, не сменился ли он в этот день
    moon_sure = True
    if not has_time:
        a = sign_at(ephem.Date(datetime(d.year, d.month, d.day, 0, 1).astimezone().utctimetuple()[:6]))[0]
        b = sign_at(ephem.Date(datetime(d.year, d.month, d.day, 23, 59).astimezone().utctimetuple()[:6]))[0]
        moon_sure = a == b
    return {
        "sun": SIGNS[int(sun_lon // 30)], "moon": SIGNS[moon_sign], "moon_sure": moon_sure,
        "lunar_day": lday, "lunar_day_sure": has_time, "illum": round(illum), "waxing": waxing,
        "destiny": destiny_number(d),
        "animal": ANIMALS[(cy - 4) % 12], "element": ELEMENTS[(cy - 4) % 10], "cn_year": cy,
        "age": (date.today().year - d.year - ((date.today().month, date.today().day) < (d.month, d.day))),
    }
