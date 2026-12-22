"""Zerodha Kite Connect access: login (request_token -> access_token), instruments,
historical candles and live LTP. Needs a Kite Connect app (api_key / api_secret)."""
import json
import os
import datetime as dt
import pandas as pd

try:
    from kiteconnect import KiteConnect
except ImportError:  # backtest with saved files still works without it
    KiteConnect = None

NIFTY_TOKEN = 256265
VIX_TOKEN = 264969
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "data", "kite_token.json")


class Kite:
    def __init__(self, cfg):
        if KiteConnect is None:
            raise RuntimeError("pip install kiteconnect")
        self.cfg = cfg
        self.kc = KiteConnect(api_key=cfg["kite_api_key"])
        self._inst = None
        self.last_q = 0.0   # time of the last price call (quote / ltp / ohlc) by any part of the bot
        for name in ("quote", "ltp", "ohlc"):
            self._stamp(name)
        tok = self._load_token()
        if tok:
            self.kc.set_access_token(tok)

    def _stamp(self, name):
        import time as _t
        fn = getattr(self.kc, name)

        def call(*a, **k):
            self.last_q = _t.time()
            return fn(*a, **k)
        setattr(self.kc, name, call)

    def quote_busy(self, gap=0.9):
        """True if another part of the bot asked Kite for prices in the last `gap` sec. The 1-sec live P&L then
        skips its own call (Kite allows about 1 price call a second) so the charts are never slowed or refused."""
        import time as _t
        return _t.time() - self.last_q < gap

    # ---- login ----
    def login_url(self):
        return self.kc.login_url()

    def complete_login(self, request_token):
        sess = self.kc.generate_session(request_token, api_secret=self.cfg["kite_api_secret"])
        self.kc.set_access_token(sess["access_token"])
        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        with open(TOKEN_FILE, "w") as f:
            json.dump({"access_token": sess["access_token"], "date": dt.date.today().isoformat(),
                       "user": sess.get("user_name", "")}, f)
        return sess.get("user_name", "")

    def _load_token(self):
        try:
            with open(TOKEN_FILE) as f:
                d = json.load(f)
            # Kite tokens die at ~06:00 IST next day
            if d.get("date") == dt.date.today().isoformat() or dt.datetime.now().hour < 6:
                return d["access_token"]
        except (OSError, ValueError, KeyError):
            pass
        return None

    def logged_in(self):
        """Kite login check. A good answer is remembered for 60 sec, so a paper Buy/Sell tap does not wait for
        an extra network call each time (it was asked 2-3 times per tap)."""
        import time as _t
        if _t.time() - getattr(self, "_ok_t", 0) < 60:
            return True
        try:
            self.kc.profile()
            self._ok_t = _t.time()
            return True
        except Exception:
            self._ok_t = 0
            return False

    # ---- data ----
    def instruments(self):
        if self._inst is None:
            df = pd.DataFrame(self.kc.instruments("NFO"))
            self._inst = df[(df["name"] == "NIFTY") & (df["segment"] == "NFO-OPT")].copy()
            self._inst["expiry"] = pd.to_datetime(self._inst["expiry"]).dt.date
        return self._inst

    def option(self, strike, side, on_date):
        """Nearest weekly expiry on/after on_date. If skip_expiry_day is set and on_date is
        the expiry day, take the next one (no same-day-expiry trades)."""
        df = self.instruments()
        exps = sorted(e for e in df["expiry"].unique() if e >= on_date)
        if self.cfg.get("skip_expiry_day", True) and exps and exps[0] == on_date:
            exps = exps[1:]
        if not exps:
            return None
        r = df[(df["expiry"] == exps[0]) & (df["strike"] == strike) & (df["instrument_type"] == side)]
        if r.empty:
            return None
        r = r.iloc[0]
        return {"token": int(r["instrument_token"]), "symbol": r["tradingsymbol"], "expiry": r["expiry"]}

    def candles(self, token, start, end, interval="minute"):
        out, s = [], pd.Timestamp(start)
        end = pd.Timestamp(end)
        while s < end:  # Kite caps minute data at 60 days per call
            e = min(s + pd.Timedelta(days=55), end)
            out += self.kc.historical_data(token, s.to_pydatetime(), e.to_pydatetime(), interval)
            s = e + pd.Timedelta(minutes=1)
        if not out:
            return pd.DataFrame(columns=["open", "high", "low", "close"])
        df = pd.DataFrame(out)
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
        df = df.set_index("date")[["open", "high", "low", "close"]].sort_index()
        # chunk boundaries repeat a bar (for daily candles the boundary day comes back twice): keep one
        return df[~df.index.duplicated(keep="last")]

    def ltp(self, symbols):
        q = self.kc.ltp(["NFO:" + s for s in symbols])
        return {k.split(":", 1)[1]: v["last_price"] for k, v in q.items()}


def load_kite_json(path):
    """Read a Kite historical JSON export ({data:[...]} or list) into an OHLC frame."""
    with open(path) as f:
        d = json.load(f)
    d = d["data"] if isinstance(d, dict) else d
    df = pd.DataFrame(d)
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    return df.set_index("date")[["open", "high", "low", "close"]].sort_index()
