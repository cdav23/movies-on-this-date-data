# Movies On This Date data

Feed for the Movies On This Date GDN app: for each calendar date, the five
biggest US wide releases (600+ theaters) that opened that day, ranked by
domestic box office, from Box Office Mojo (1980 on).

- Films that opened limited count on the Friday of their first 600+ theater weekend.
- Dates with fewer than five wide releases are filled with that day's biggest limited openings (`"lim": 1`).
- Re-releases and special editions are left out.

`model/build.py` rebuilds every Monday afternoon (GitHub Actions) and publishes
`MM-DD.json` files to the `feed` branch. `model/state/` caches lookups so each
run only refetches the current and previous year.

Each file: `{"d": "12-04", "films": [{"t": title, "y": year, "g": gross, "th": theaters, "lim": 0|1, "p": IMDb poster base URL}]}`
