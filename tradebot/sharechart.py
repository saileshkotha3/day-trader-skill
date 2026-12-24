"""Chart PICTURE of a share for 🔒 private sharing: daily candles, EMA 21/50, support/resistance, and every breakout /
breakdown marked ⏳ ✓ ? ✗ fake ✗ failed (same rules as the Kite-style chart, sr.js), plus a details box.
Viewers can't open your PC's chart page, so they get this picture (forward-protected). Information, not a tested signal.
"""
import datetime as dt
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "share_charts")
COLOR = dict(wait="#9e9e9e", real="#089981", doubt="#f9a825", fake="#f23645", failed="#b71c1c")
LABEL = dict(wait="wait", real="\u2713", doubt="?", fake="\u2717 fake", failed="\u2717 failed")
TEXT = dict(wait="(not confirmed yet)", real="", doubt="(weak - held but no push)", fake="(closed back within 3 candles)",
            failed="(held, then fell back)")


def _atr(B, n=14):
    a, out = None, []
    for i, b in enumerate(B):
        tr = max(b["high"] - b["low"], abs(b["high"] - B[i - 1]["close"]), abs(b["low"] - B[i - 1]["close"])) if i else b["high"] - b["low"]
        a = tr if a is None else a + (tr - a) / n
        out.append(a)
    return out


def _ema(B, n):
    k, e, out = 2 / (n + 1), None, []
    for b in B:
        e = b["close"] if e is None else e + k * (b["close"] - e)
        out.append(e)
    return out


def _pivots(B, n):
    P = []
    for i in range(n, len(B) - n):
        w = B[i - n:i + n + 1]
        if all(x["high"] <= B[i]["high"] for x in w):
            P.append((B[i]["high"], i, "H"))
        if all(x["low"] >= B[i]["low"] for x in w):
            P.append((B[i]["low"], i, "L"))
    return P


def levels(B, n=5, each=3):
    if len(B) < 2 * n + 5:
        return [], []
    atr, cur = _atr(B)[-1], B[-1]["close"]
    tol = max(0.5 * atr, cur * 0.0015)
    G = []
    for p, i, k in sorted(_pivots(B, n)):
        if G and p - G[-1]["hi"] <= tol:
            G[-1]["pts"].append(p)
            G[-1]["hi"] = p
        else:
            G.append(dict(pts=[p], hi=p))
    lv = [sum(g["pts"]) / len(g["pts"]) for g in G]
    res = sorted(x for x in lv if x > cur + 0.1 * atr)[:each]
    sup = sorted((x for x in lv if x < cur - 0.1 * atr), reverse=True)[:each]
    return res, sup


def breakouts(B, look=20):
    """Port of sr.js breakouts(): status wait / real / doubt / fake / failed for each close above the 20-candle high."""
    out, A, last = [], _atr(B), -99
    for i in range(look + 1, len(B)):
        lvl = max(x["high"] for x in B[i - look:i])
        prev = max(x["high"] for x in B[i - look - 1:i - 1])
        b = B[i]
        if not b["close"] > lvl or B[i - 1]["close"] > prev or i - last < 5:
            continue
        last = i
        after = B[i + 1:i + 4]
        fake = any(x["close"] < lvl for x in after)
        conf = not fake and len(after) >= 3 and after[2]["close"] > b["high"]
        later = B[i + 4:i + 16]
        lost = (not fake and len(after) >= 3) and any(x["close"] < lvl - 0.5 * A[i] for x in later)
        st = "fake" if fake else "wait" if len(after) < 3 else "failed" if lost else "real" if conf else "doubt"
        out.append(dict(i=i, lvl=lvl, status=st))
    return out


def _neg(B):
    return [dict(b, open=-b["open"], high=-b["low"], low=-b["high"], close=-b["close"]) for b in B]


def analyse(B):
    up = [dict(x, side="up") for x in breakouts(B)]
    dn = [dict(x, side="down", lvl=-x["lvl"]) for x in breakouts(_neg(B))]
    res, sup = levels(B)
    return sorted(up + dn, key=lambda x: x["i"]), res, sup


def render(sym, B, info="", path=None):
    """B: daily bars (dict time/open/high/low/close/volume, oldest first). Returns (png path, details text)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    ev, res, sup = analyse(B)
    n0 = max(0, len(B) - 130)
    V = B[n0:]
    e21, e50 = _ema(B, 21)[n0:], _ema(B, 50)[n0:]
    fig = plt.figure(figsize=(8, 6.2), dpi=130)
    ax = fig.add_axes([0.06, 0.30, 0.84, 0.62])
    for k, b in enumerate(V):
        c = "#26a69a" if b["close"] >= b["open"] else "#ef5350"
        ax.plot([k, k], [b["low"], b["high"]], color=c, lw=0.8)
        ax.add_patch(Rectangle((k - 0.32, min(b["open"], b["close"])), 0.64, max(abs(b["close"] - b["open"]), 1e-9), color=c))
    ax.plot(range(len(V)), e21, color="#2962ff", lw=1, label="EMA 21")
    ax.plot(range(len(V)), e50, color="#f7a600", lw=1, label="EMA 50")
    for j, p in enumerate(res):
        ax.axhline(p, color="#f23645", lw=0.9, ls="-" if j == 0 else ":")
        ax.text(len(V) + 0.5, p, f"R{j + 1} {p:,.1f}", color="#f23645", fontsize=7, va="center")
    for j, p in enumerate(sup):
        ax.axhline(p, color="#089981", lw=0.9, ls="-" if j == 0 else ":")
        ax.text(len(V) + 0.5, p, f"S{j + 1} {p:,.1f}", color="#089981", fontsize=7, va="center")
    rng = max(b["high"] for b in V) - min(b["low"] for b in V)
    for x in ev:
        k = x["i"] - n0
        if k < 0:
            continue
        b, col = B[x["i"]], COLOR[x["status"]]
        if x["side"] == "up":
            ax.annotate(("\u25b2 " if x["status"] in ("real", "doubt", "wait") else "\u25bc ") + LABEL[x["status"]], (k, b["high"] + 0.02 * rng),
                        color=col, fontsize=7, ha="center", va="bottom", fontweight="bold")
        else:
            ax.annotate(("\u25bc " if x["status"] in ("real", "doubt", "wait") else "\u25b2 ") + LABEL[x["status"]], (k, b["low"] - 0.02 * rng),
                        color=col, fontsize=7, ha="center", va="top", fontweight="bold")
    step = max(1, len(V) // 6)
    ax.set_xticks(range(0, len(V), step))
    ax.set_xticklabels([dt.datetime.utcfromtimestamp(V[k]["time"]).strftime("%d %b") for k in range(0, len(V), step)], fontsize=7)
    ax.tick_params(axis="y", labelsize=7)
    ax.set_xlim(-1, len(V) + 6)
    ax.grid(alpha=0.15)
    ax.legend(loc="upper left", fontsize=7, frameon=False)
    px = B[-1]["close"]
    ax.set_title(f"{sym}  {px:,.2f}   (daily)", fontsize=11, fontweight="bold", loc="left")
    last = ev[-4:]
    lines = ["".join(ch for ch in info if ord(ch) < 0x2600 or ch in "\u2713\u2717").strip()] if info else []
    lines.append("Resistance: " + ("  ".join(f"{p:,.1f} (+{100 * (p / px - 1):.1f}%)" for p in res) or "none near")
                 + "\nSupport: " + ("  ".join(f"{p:,.1f} ({100 * (p / px - 1):.1f}%)" for p in sup) or "none near"))
    for x in reversed(last):
        d = dt.datetime.utcfromtimestamp(B[x["i"]]["time"]).strftime("%d %b")
        lines.append(f"{d}: {'breakout above' if x['side'] == 'up' else 'breakdown below'} {x['lvl']:,.1f} -> {LABEL[x['status']]} {TEXT[x['status']]}")
    lines.append("\u2713 confirmed  ? weak  wait = not confirmed yet  \u2717 fake = back within 3 candles  \u2717 failed = held, then fell back. Not advice.")
    fig.text(0.06, 0.25, "\n".join(lines), fontsize=7.6, va="top", family="DejaVu Sans")
    os.makedirs(OUT, exist_ok=True)
    path = path or os.path.join(OUT, sym.replace("&", "_") + ".png")
    fig.savefig(path)
    plt.close(fig)
    return path, "\n".join(lines[:-1])


def for_symbol(kite, sym, info=""):
    import modpage
    d = modpage.chart(kite, sym, "1D", "1Y")
    if d.get("error") or not d.get("bars"):
        raise RuntimeError(d.get("error") or "no candles")
    return render(sym, d["bars"], info)


def list_card(title, rows, note="", path=None):
    """Picture of a module list, like the Modules screen. rows: dict(sym, tag ('fake'/'failed'/''), icon, sub, price, chg)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    n = max(1, len(rows))
    h = 1.3 + 0.62 * n + (0.4 if note else 0)
    fig = plt.figure(figsize=(6, h), dpi=150)
    fig.patch.set_facecolor("#f3f4f8")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 6)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.text(0.25, h - 0.45, title, fontsize=13, fontweight="bold", va="center", color="#131722")
    y = h - 0.85
    if note:
        ax.text(0.25, y, note, fontsize=7.5, color="#787b86", va="center")
        y -= 0.4
    ax.add_patch(FancyBboxPatch((0.2, y - 0.62 * n + 0.08), 5.6, 0.62 * n - 0.1, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="white", ec="#e0e3eb", lw=0.8))
    for k, r in enumerate(rows):
        top = y - 0.62 * k
        t = ax.text(0.4, top - 0.2, r["sym"], fontsize=10.5, fontweight="bold", va="center", color="#131722")
        if r.get("tag"):
            bb = t.get_window_extent(renderer=fig.canvas.get_renderer())
            w = ax.transData.inverted().transform((bb.x1, bb.y0))[0] + 0.12
            ax.text(w, top - 0.2, f" \u2717 {r['tag']} ", fontsize=7.5, color="white", va="center", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.25", fc=COLOR.get(r["tag"], "#b71c1c"), ec="none"))
        ax.text(0.4, top - 0.45, r.get("sub", ""), fontsize=7.3, color="#5d606b", va="center")
        ax.text(5.6, top - 0.2, r.get("price", ""), fontsize=10, fontweight="bold", ha="right", va="center", color="#131722")
        c = r.get("chg", "")
        ax.text(5.6, top - 0.45, c, fontsize=7.5, ha="right", va="center", color="#f23645" if c.startswith("-") else "#089981")
        if k < len(rows) - 1:
            ax.plot([0.3, 5.7], [top - 0.6, top - 0.6], color="#eef0f4", lw=0.8)
    os.makedirs(OUT, exist_ok=True)
    path = path or os.path.join(OUT, "list.png")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def card_from_text(text):
    """Build the list picture from a shared module text (lines '✅/⚠️/🔻 SYM ✗ kind price · ...')."""
    import re
    lines = [x for x in text.split("\n") if x.strip()]
    title = "".join(ch for ch in (lines[0] if lines else "List") if ord(ch) < 0x2600).strip()
    rows = []
    for ln in lines:
        p = ln.split()
        if len(p) > 3 and p[2] == "\u2717":
            rest = " ".join(p[4:])
            m = re.match(r"([\d,.]+)\s*\u00b7?\s*(.*)", rest)
            price, sub = (m.group(1), m.group(2)) if m else ("", rest)
            icon = {"\u2705": "uptrend", "\u26a0": "downtrend"}.get(p[0].replace("\ufe0f", ""), "")
            rows.append(dict(sym=p[1], tag=p[3], price=price, sub=(icon + " \u00b7 " if icon else "") + sub[:70]))
    return list_card(title or "List", rows[:25], "\u2717 fake = back within 3 days   \u2717 failed = held 3+ days, then back   (not advice)") if rows else None
