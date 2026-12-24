"""📒 My day: NIFTY chart of one day with every paper trade marked (buy ▲ / sell ▼) and the day's P&L.

Web page /d (keyboard 📒, or /day): date box with ◀ ▶, 1m / 5m candles, markers for the Buy CE / Buy PE panel trades
(manual_paper.json) and the 🔁 failed-breakout paper book (frev_paper.json), and a list: time in -> out, contract,
buy -> sell, net Rs after charges. Paper only, read-only page.
"""
import calendar
import datetime as dt
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
NIFTY = 256265
BOOKS = (("manual_paper.json", "Panel"), ("frev_paper.json", "\U0001f501 Failed BO"))


def _ts(s):
    t = dt.datetime.fromisoformat(str(s)[:19].replace("T", " "))
    return calendar.timegm(t.replace(second=0).timetuple())


def trades(day):
    """All paper trades bought or sold on `day` (YYYY-MM-DD), oldest first."""
    out = []
    for fn, book in BOOKS:
        try:
            with open(os.path.join(DATA, fn)) as f:
                B = json.load(f)
        except (OSError, ValueError):
            continue
        op = B.get("open") or []
        op = [op] if isinstance(op, dict) else op
        for p, is_open in [(x, False) for x in B.get("closed", [])] + [(x, True) for x in op]:
            t_in, t_out = str(p.get("time", "")), str(p.get("exit_time", "") or "")
            if not (t_in.startswith(day) or t_out.startswith(day)):
                continue
            out.append(dict(book=book, id=p.get("id"), sym=p.get("symbol") or p.get("sym"), side=p.get("side"),
                            qty=p.get("qty"), entry=p.get("entry"), exit=None if is_open else p.get("exit"),
                            t_in=t_in[11:16] if t_in.startswith(day) else "", t_out=t_out[11:16] if t_out.startswith(day) else "",
                            ts_in=_ts(t_in) if t_in.startswith(day) else None,
                            ts_out=_ts(t_out) if t_out.startswith(day) else None,
                            net=None if is_open else round(float(p.get("net") or 0)), why=p.get("why", ""),
                            open=is_open, last=p.get("last")))
    out.sort(key=lambda x: x["ts_in"] or x["ts_out"] or 0)
    return out


def data(kite, day=None, iv="1"):
    day = day or dt.date.today().isoformat()
    d = dt.date.fromisoformat(day)
    T = trades(day)
    candles, err = [], ""
    try:
        c = kite.candles(NIFTY, dt.datetime.combine(d, dt.time(9, 15)), dt.datetime.combine(d, dt.time(15, 31)),
                         "5minute" if str(iv) == "5" else "minute")
        candles = [[calendar.timegm(t.timetuple()), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])]
                   for t, r in c.iterrows()]
    except Exception as e:
        err = f"NIFTY candles: {type(e).__name__}: {e}"
    done = [t["net"] for t in T if t["net"] is not None]
    return dict(day=day, iv=str(iv), candles=candles, trades=T, err=err,
                total=sum(done), n=len(done), wins=sum(1 for x in done if x > 0), open=sum(1 for t in T if t["open"]))
