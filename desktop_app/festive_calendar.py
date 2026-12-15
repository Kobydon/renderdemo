"""
Which celebration to show on a given day (the website uses the same rules in festive-calendar.ts).

Most important first:
  6 Aug ............................ Happy Birthday to our developer
  1 Jan ............................ Happy New Year
  6 Mar ............................ Ghana Independence Day
  Eid al-Fitr (about 4 days) / Eid al-Adha (about 5 days)
  Palm Sunday .. Easter Monday ...... Holy Week / Good Friday / Easter
  First Friday of December .......... Farmers' Day
  7 Jan, 1 May, 1 Jul, 21 Sep ........ Constitution Day, May Day, Republic Day, Founder's Day
  The month Easter falls in ......... Easter season (if that is March: only the two weeks around Easter)
  Ramadan ........................... Ramadan Kareem
  December .......................... Christmas
  March ............................. Ghana Month
Islamic dates use the standard tabular Hijri calendar, which can differ by a day from the moon sighting,
so Eid is shown for a few days.
Python 3.7, standard library only.
"""
import datetime

DEV_NAME = "Kevin"          # the developer's name on the 6 August birthday greeting
DEV_BIRTHDAY = (8, 6)       # (month, day)


def easter_sunday(year):
    """Western (Gregorian) Easter Sunday."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def hijri(d):
    """(year, month, day) in the tabular Islamic calendar."""
    jd = d.toordinal() + 1721425            # Julian day number at noon
    l = jd - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    m = (24 * l) // 709
    day = l - (709 * m) // 24
    y = 30 * n + j - 30
    return y, m, day


def first_friday_of_december(year):
    d = datetime.date(year, 12, 1)
    return d + datetime.timedelta(days=(4 - d.weekday()) % 7)


def theme_for(d=None):
    """{'theme': ..., 'title': ..., 'sub': ...} for the day, or None when nothing is celebrated."""
    d = d or datetime.date.today()
    y, m, day = d.year, d.month, d.day

    def t(theme, title, sub=""):
        return {"theme": theme, "title": title, "sub": sub}

    if (m, day) == DEV_BIRTHDAY:
        return t("birthday", "Happy Birthday, %s!" % DEV_NAME, "To our amazing developer \U0001F389")
    if (m, day) == (1, 1):
        return t("newyear", "Happy New Year %d!" % y, "Wishing you a prosperous year")
    if (m, day) == (3, 6):
        return t("ghana", "Happy Independence Day!", "Ghana @ %d \U0001F1EC\U0001F1ED" % (y - 1957))
    hy, hm, hd = hijri(d)
    if (hm == 10 and hd <= 3) or (hm == 9 and hd >= 30):
        return t("eid", "Eid Mubarak!", "Happy Eid al-Fitr")
    if hm == 12 and 9 <= hd <= 13:
        return t("eid", "Eid Mubarak!", "Happy Eid al-Adha")
    easter = easter_sunday(y)
    delta = (d - easter).days
    if delta == -2:
        return t("easter", "Good Friday", "Christ died for us")
    if delta in (0, 1):
        return t("easter", "He is Risen!", "Happy Easter")
    if -7 <= delta < 0:
        return t("easter", "Holy Week", "Hosanna in the highest")
    if d == first_friday_of_december(y):
        return t("farmers", "Happy Farmers' Day", "Thank you to our farmers & fishers")
    national = {(1, 7): ("Constitution Day", "One nation, one people"),
                (5, 1): ("Happy May Day", "Celebrating every worker"),
                (7, 1): ("Happy Republic Day", "Ghana, our homeland"),
                (9, 21): ("Founder's Day", "Honouring Osagyefo Dr Kwame Nkrumah")}
    if (m, day) in national:
        title, sub = national[(m, day)]
        return t("ghana", title, sub)
    if (easter.month != 3 and m == easter.month) or 0 <= delta <= 7:
        return t("easter", "He is Risen!", "Happy Easter season")
    if hm == 9:
        return t("ramadan", "Ramadan Kareem", "Wishing you a blessed month")
    if m == 12:
        return t("christmas", "Merry Christmas", "& a Happy New Year!")
    if m == 3:
        return t("ghana", "Ghana Month", "Proudly Ghanaian \U0001F1EC\U0001F1ED")
    return None
