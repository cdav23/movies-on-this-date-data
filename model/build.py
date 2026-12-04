"""Build the Movies On This Date feed from Box Office Mojo.

For every calendar date: the five biggest US wide releases (600+ theaters)
that opened that day, by domestic gross. Films that opened limited are filed
under the Friday of their first 600+ theater weekend. Dates with fewer than
five wide releases are filled with that date's biggest limited openings.

Writes ../feed/MM-DD.json (366 files). Cached lookups live in state/ so a
weekly run only fetches the current and previous year plus anything new.
"""
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
STATE = HERE / "state"
FEED = HERE.parent / "feed"
UA = {"User-Agent": "Mozilla/5.0 (movies-on-this-date-data feed builder)"}
FIRST_YEAR = 1977
WIDE = 600
LAST_PLATFORM_YEAR = 1982
TOP = 5
# Average US ticket price by year: Box Office Mojo's adjuster table (NATO
# figures) through 2018, NATO 2019-2021, The Numbers' estimates since.
# Years past the table use its last price. Update each January.
TICKET = {
    1977: 2.23, 1978: 2.34, 1979: 2.51, 1980: 2.69, 1981: 2.78, 1982: 2.94, 1983: 3.15, 1984: 3.36,
    1985: 3.55, 1986: 3.71, 1987: 3.91, 1988: 4.11, 1989: 3.97, 1990: 4.23, 1991: 4.21, 1992: 4.15,
    1993: 4.14, 1994: 4.18, 1995: 4.35, 1996: 4.42, 1997: 4.59, 1998: 4.69, 1999: 5.08, 2000: 5.39,
    2001: 5.66, 2002: 5.81, 2003: 6.03, 2004: 6.21, 2005: 6.41, 2006: 6.55, 2007: 6.88, 2008: 7.18,
    2009: 7.50, 2010: 7.89, 2011: 7.93, 2012: 7.96, 2013: 8.13, 2014: 8.17, 2015: 8.43, 2016: 8.65,
    2017: 8.97, 2018: 9.14, 2019: 9.16, 2020: 9.18, 2021: 10.17, 2022: 10.53, 2023: 10.94, 2024: 11.31,
    2025: 11.31,
}


def price(y):
    return TICKET.get(y, TICKET[max(TICKET)])


def adjusted(f):
    """Gross in today's ticket prices (release-year price, by the page year)."""
    return int(f["gross"] * price(max(TICKET)) / price(f["y"]))


MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}

requests = 0


def get(url):
    global requests
    for attempt in range(4):
        try:
            requests += 1
            time.sleep(1.5)
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            if attempt == 3:
                raise
            print("retry", url, e, flush=True)
            time.sleep(5 * (attempt + 1))


def load(name, default):
    p = STATE / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(name, obj):
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(obj, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def text(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def num(s):
    return int(re.sub(r"[^\d]", "", s) or 0)


def year_films(y):
    """Original releases on Box Office Mojo's release-year page (top 200)."""
    t = get(f"https://www.boxofficemojo.com/year/{y}/?grossesOption=totalGrosses")
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", t, re.S)[1:]:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(tds) < 11:
            continue
        # a gray subtitle under the title marks a re-release, special edition or IMAX run
        if "a-color-secondary" in tds[1]:
            continue
        rl = re.search(r"/release/(rl\d+)/", tds[1])
        m = re.match(r"\w{3} (\w{3}) (\d+)", text(tds[10]))
        if not rl or not m:
            continue
        out.append({"rl": rl.group(1), "t": text(tds[1]), "y": y,
                    "date": dt.date(y, MON[m.group(1)], int(m.group(2))).isoformat(),
                    "gross": num(text(tds[5])), "maxth": num(text(tds[6])), "openth": num(text(tds[9]))})
    return out


def go_wide(f):
    """Friday of the first weekend in 600+ theaters, and that weekend's count."""
    t = get(f"https://www.boxofficemojo.com/release/{f['rl']}/weekend/")
    start = dt.date.fromisoformat(f["date"])
    for row in re.findall(r"<tr>(.*?)</tr>", t, re.S)[1:]:
        c = [text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(c) < 5:
            continue
        m = re.match(r"(\w{3}) (\d+)", c[0])
        if not m or m.group(1) not in MON:
            continue
        th = num(c[4])
        if th >= WIDE:
            d = dt.date(start.year, MON[m.group(1)], int(m.group(2)))
            while d < start:
                d = d.replace(year=d.year + 1)
            return [d.isoformat(), th]
    return None


def release_info(rl):
    """IMDb poster for a release: base URL, size suffix stripped (the app adds one)."""
    t = get(f"https://www.boxofficemojo.com/release/{rl}/")
    # base URL up to the size suffix; older posters have no "@" before it
    p = re.search(r"https://m\.media-amazon\.com/images/M/[^\"' ]+?(?=\._V1_)", t)
    return {"p": p.group(0) if p else ""}


def main():
    this_year = dt.datetime.now().year
    years = load("years.json", {})
    for y in range(FIRST_YEAR, this_year + 1):
        if str(y) not in years or y >= this_year - 1:
            try:
                years[str(y)] = year_films(y)
                print("year", y, len(years[str(y)]), flush=True)
            except Exception as e:
                if str(y) not in years:
                    raise
                print("year", y, "kept saved copy:", e, flush=True)
    save("years.json", years)

    films = [f for y in years.values() for f in y]
    wide = load("wide.json", {})
    recent = str(this_year - 1)
    for f in films:
        if f["openth"] >= WIDE or f["maxth"] < WIDE or f["y"] <= LAST_PLATFORM_YEAR:
            continue
        # recheck recent films still expanding; older answers are final
        if f["rl"] not in wide or (wide[f["rl"]] is None and f["date"][:4] >= recent):
            try:
                wide[f["rl"]] = go_wide(f)
            except Exception as e:
                print("go-wide skipped", f["rl"], e, flush=True)
    save("wide.json", wide)

    by_wide, by_limited = {}, {}
    for f in films:
        # before 1983 even big films opened small and spread city by city, so
        # an eventual 600+ release counts on its opening date (Star Wars, May 25)
        early = f["y"] <= LAST_PLATFORM_YEAR and f["maxth"] >= WIDE
        if f["openth"] >= WIDE or early:
            by_wide.setdefault(f["date"][5:], []).append(dict(f, th=f["openth"], lim=0))
        else:
            by_limited.setdefault(f["date"][5:], []).append(dict(f, th=f["openth"], lim=1))
            w = wide.get(f["rl"])
            if w:
                by_wide.setdefault(w[0][5:], []).append(dict(f, date=w[0], th=w[1], lim=0))

    info = load("releases.json", {})
    FEED.mkdir(exist_ok=True)
    days = [(dt.date(2024, 1, 1) + dt.timedelta(i)).strftime("%m-%d") for i in range(366)]
    short = 0
    fetched = 0
    for k in days:
        pick = sorted(by_wide.get(k, []), key=lambda f: -adjusted(f))[:TOP]
        if len(pick) < TOP:
            short += 1
            seen = {f["rl"] for f in pick}
            pick += [f for f in sorted(by_limited.get(k, []), key=lambda f: -adjusted(f)) if f["rl"] not in seen][:TOP - len(pick)]
        out = []
        for f in pick:
            if f["rl"] not in info:
                try:
                    info[f["rl"]] = release_info(f["rl"])
                    fetched += 1
                    if fetched % 50 == 0:
                        save("releases.json", info)
                except Exception as e:
                    # no poster this run; not cached, so the next run tries again
                    print("poster skipped", f["rl"], e, flush=True)
            out.append({"t": f["t"], "y": int(f["date"][:4]), "g": f["gross"], "a": adjusted(f), "th": f["th"], "lim": f["lim"],
                        "p": info.get(f["rl"], {}).get("p", "")})
        (FEED / f"{k}.json").write_text(json.dumps({"d": k, "films": out}, separators=(",", ":")), encoding="utf-8")
    save("releases.json", info)
    print(f"films {len(films)}  short dates {short}  requests {requests}")
    print("BUILD=1")


if __name__ == "__main__":
    sys.exit(main())
