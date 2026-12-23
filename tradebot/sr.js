// Support / resistance + breakout quality (fake breakout check). Shared by modules.html (stock charts) and
// webchart.html (NIFTY live). Bars: [{time,open,high,low,close,volume}], oldest first. Information, not a tested signal.
(function (g) {
  function atrS(B, n) {
    n = n || 14; let a = null; const out = [];
    for (let i = 0; i < B.length; i++) {
      const b = B[i], tr = i ? Math.max(b.high - b.low, Math.abs(b.high - B[i - 1].close), Math.abs(b.low - B[i - 1].close)) : b.high - b.low;
      a = a == null ? tr : a + (tr - a) / n; out.push(a);
    }
    return out;
  }
  function rsiS(B, n) {
    n = n || 14; let up = null, dn = null; const out = [null];
    for (let i = 1; i < B.length; i++) {
      const d = B[i].close - B[i - 1].close, u = Math.max(d, 0), w = Math.max(-d, 0);
      up = up == null ? u : up + (u - up) / n; dn = dn == null ? w : dn + (w - dn) / n;
      out.push(dn ? 100 - 100 / (1 + up / dn) : 100);
    }
    return out;
  }
  function pivots(B, n, upto) {
    const P = [], end = Math.min(upto == null ? B.length : upto, B.length);
    for (let i = n; i < end - n; i++) {
      let hi = true, lo = true;
      for (let j = i - n; j <= i + n; j++) {
        if (B[j].high > B[i].high) hi = false;
        if (B[j].low < B[i].low) lo = false;
      }
      if (hi) P.push({ p: B[i].high, i, k: 'H' });
      if (lo) P.push({ p: B[i].low, i, k: 'L' });
    }
    return P;
  }
  // Levels: swing highs/lows grouped within ~half an ATR; more touches + more recent = stronger.
  function srLevels(B, opt) {
    opt = opt || {}; const n = opt.n || 5, each = opt.each || 3;
    if (B.length < 2 * n + 5) return { res: [], sup: [], atr: null };
    const A = atrS(B), atr = A[A.length - 1], cur = opt.price || B[B.length - 1].close;
    const tol = Math.max(0.5 * atr, cur * 0.0015);
    const P = pivots(B, n).sort((a, b) => a.p - b.p), L = [];
    for (const x of P) {
      const g_ = L[L.length - 1];
      if (g_ && x.p - g_.hi <= tol) { g_.pts.push(x); g_.hi = x.p; } else L.push({ pts: [x], hi: x.p });
    }
    const lv = L.map(g_ => {
      const s = g_.pts.reduce((a, x) => a + x.p, 0) / g_.pts.length, last = Math.max(...g_.pts.map(x => x.i));
      return { p: s, touches: g_.pts.length, last, score: g_.pts.length + last / B.length };
    });
    const res = lv.filter(l => l.p > cur + 0.1 * atr).sort((a, b) => a.p - b.p).slice(0, each);
    const sup = lv.filter(l => l.p < cur - 0.1 * atr).sort((a, b) => b.p - a.p).slice(0, each);
    return { res, sup, atr };
  }
  // Breakouts above the previous `look` candles' high, each scored on 6 checks.
  function breakouts(B, opt) {
    opt = opt || {}; const look = opt.look || 20, out = [];
    if (B.length < look + 3) return out;
    const A = atrS(B), R = rsiS(B), hasV = B.some(b => b.volume), piv = pivots(B, 3).filter(x => x.k == 'H');
    let lastI = -99;
    for (let i = look + 1; i < B.length; i++) {
      let lvl = -Infinity, j0 = i - 1, prev = -Infinity;
      for (let j = i - look; j < i; j++) if (B[j].high > lvl) { lvl = B[j].high; j0 = j; }
      for (let j = i - look - 1; j < i - 1; j++) prev = Math.max(prev, B[j].high);
      const b = B[i];
      if (!(b.close > lvl) || B[i - 1].close > prev || i - lastI < 5) continue;
      lastI = i;
      let av = 0; for (let j = i - look; j < i; j++) av += (B[j].volume || 0); av /= look;
      const rng = b.high - b.low, w = rng > 0 ? (b.close - b.low) / rng : 0.5;
      const above = piv.filter(x => x.i < i - 3 && x.p > b.close).map(x => x.p);
      const next = above.length ? Math.min(...above) : null;
      const after = B.slice(i + 1, i + 4), failed = after.some(x => x.close < lvl);
      const C = {
        vol: hasV ? (b.volume || 0) >= 1.5 * av : null,
        strong: w >= 0.65,
        clear: b.close - lvl >= 0.2 * A[i],
        div: R[i] != null && R[j0] != null ? R[i] >= R[j0] - 1 : null,
        room: next == null ? true : next - b.close >= A[i],
        follow: failed ? false : after.length >= 3 ? true : null,
      };
      const ok = Object.values(C).filter(v => v === true).length, known = Object.values(C).filter(v => v !== null).length;
      const status = failed ? 'fake' : ok >= Math.min(4, known) && C.strong ? 'real' : 'doubt';
      out.push({ i, time: b.time, lvl, close: b.close, next, checks: C, ok, known, status, buyers: Math.round(100 * w),
                 volx: hasV && av ? +(b.volume / av).toFixed(1) : null });
    }
    return out.slice(-40);
  }
  const NAMES = { vol: 'Volume ≥ 1.5× average', strong: 'Strong close (buyers ≥ 65%, no long upper wick)', clear: 'Clear close above the level',
                  div: 'No RSI divergence (RSI not lower than at the old high)', room: 'Room to the next resistance (≥ 1 ATR)',
                  follow: 'Follow-through: no close back below the level in 3 candles' };
  g.SR = { srLevels, breakouts, atrS, NAMES };
})(window);
