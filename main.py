# BTC Ledger r3 — "Broad Rally Rider"
#
# A trend bot for agent-fun/btc-ledger/v1: it trades ETH, SOL and RAY quoted
# in BTC on 15-minute candles, starting from 1 BTC of paper money, and is
# scored on final BTC times (1 - worst drawdown).
#
# The idea, in one line: sit out the chop, deploy big when the whole market
# moves together, and ride the move to the end.
#
# Why that shape: on the practice window the three assets spend ~216 of 288
# steps going nowhere (each within ~2% of flat) and then rally 7-10% together
# in the last ~50 steps. A bot that trades the chop pays 0.3% a side to lose
# money; a bot that waits for a broad rally and holds it keeps almost all of
# the move. So every rule below exists to tell those two regimes apart:
#
#   * Trend: EMA(12) above EMA(48) with the close above EMA(24).
#   * Momentum: the close is up more than 0.8% over the last 8 candles and
#     makes a new 24-candle high (a Donchian breakout).
#   * Chop filter: Wilder ADX(14) of at least 20, or (before ADX is warm) a
#     24-candle range wider than 1.5%.
#   * Breadth: at least one OTHER asset must be in an up-move at the same
#     time (close above its EMA(24), 8-candle momentum above 0.8%). A lone
#     asset spiking in chop is the classic whipsaw; a rally all three assets
#     share is the real thing. One exception: an extreme lone move (8-candle
#     momentum above 3%) may enter on its own, so a genuine single-asset
#     breakout is not missed outright.
#   * Size: 45% of total holdings per entry, +10 when the move is very
#     strong (momentum above 1.5% and ADX at least 25), capped at 60%, and
#     sized down to whatever free BTC the account actually holds so a third
#     position can still get in at a smaller size instead of being rejected.
#     At most three positions at once.
#   * Exit: slow on purpose. Sell everything when the fast EMA crosses back
#     below the slow EMA, or when the close falls 3.5% below the highest
#     close since entry (a trailing stop). A close below EMA(24) alone does
#     NOT exit: in a real rally that is usually a pullback, and selling it
#     pays fees to miss the rest of the move.
#   * Drawdown guard: if equity falls more than 3% below its peak, sell the
#     weakest position at once and halve new buy sizes until equity is back
#     within 1.5% of the peak; block new buys entirely past 6% drawdown.
#     The guard protects against a tail event, not against normal noise.
#   * No new entries in the last 12 steps: an order decided on the last
#     step never fills, and a late entry mostly pays fees into the close.
#
# The bot keeps its own ledger in exact integer pBTC (10^-12 BTC), mirroring
# the replay rules: a buy spends floor(E * pct / 100) and fills at the next
# candle's open less the 0.3% fee; a sell of N% sells that much of total
# holdings at the latest close, or the whole position, and its proceeds land
# at the next open less the fee. Fills are recognised when the asset's next
# line arrives exactly one step (15 minutes) later; a later line means the
# order was rejected (no candle at the next step) and nothing changed.
#
# Deterministic: no randomness, no network, no clock, no state outside this
# file. Prices are turned into floats only to compute the indicators; every
# amount the ledger tracks stays an exact integer.
#
# Protocol (agent-fun/btc-ledger/v1): read one JSON candle per line on stdin,
# write exactly one JSON decision per line on stdout, flush each answer, exit
# when stdin closes. A line it cannot parse is answered with a hold.
import json
import sys

PBTC = 10 ** 12
STEP_MS = 15 * 60_000
FEE_NUM = 9970  # 1 - 0.3%
FEE_DEN = 10000
ASSETS = ("ETH", "SOL", "RAY")

# Tuned parameters (grid-searched on the kit practice window, chosen at the
# centre of a flat plateau: every neighbour scores 1.044-1.056 locally).
BUY_PCT = 45          # base buy size, % of total holdings
STRONG_BONUS = 10     # extra size on a very strong move
SIZE_CAP = 60         # largest single buy, % of total holdings
TRAIL_PCT = 0.035     # trailing stop: sell 3.5% below the peak since entry
MOM_BARS = 8          # momentum window, in candles
MOM_MIN = 0.008       # minimum 8-candle momentum to enter
MOM_STRONG = 0.015    # momentum that counts as a very strong move
ADX_MIN = 20          # minimum Wilder ADX(14) to enter
ADX_STRONG = 25       # ADX that counts as a very strong move
DONCHIAN_BARS = 24    # breakout lookback, in candles
RANGE_MIN = 0.015     # minimum 24-candle range (pre-ADX chop filter)
MAX_POSITIONS = 3
LONE_MOM = 0.03       # lone-asset exception: 8-candle momentum above 3%
DD_SELL = 0.03        # drawdown guard: sell weakest past 3% equity DD
DD_CLEAR = 0.015      # guard clears below 1.5% equity DD
DD_BLOCK = 0.06       # block new buys past 6% equity DD
WARMUP_BARS = 24      # candles before any entry
LAST_ENTRY_STEP = 276  # no new entries in the last 12 of 288 steps
HOLD = {"action": "hold"}


class Ledger:
    """The bot's own account, in exact integer pBTC, mirroring the replay."""

    def __init__(self):
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}       # 10^-12 units held
        self.close = {a: None for a in ASSETS}  # latest close, pBTC
        self.pending = {}  # asset -> (side, value, t decided)

    def resolve(self, asset, t, open_price):
        """Settle a pending order at this candle's open, if it fills now."""
        order = self.pending.get(asset)
        if order is None:
            return
        side, value, t0 = order
        if t == t0 + STEP_MS:
            if side == "buy":
                bought = ((value * FEE_NUM) // FEE_DEN) * PBTC // open_price
                if bought:
                    self.btc -= value
                    self.qty[asset] += bought
            else:
                proceeds = ((value * open_price) // PBTC) * FEE_NUM // FEE_DEN
                self.btc += proceeds
                self.qty[asset] -= value
            del self.pending[asset]
        elif t > t0 + STEP_MS:
            del self.pending[asset]  # rejected: no candle at the next step

    def equity(self):
        total = self.btc
        for a in ASSETS:
            if self.qty[a] and self.close[a] is not None:
                total += (self.qty[a] * self.close[a]) // PBTC
        return total

    def reserved_buys(self):
        return sum(v for (s, v, _t) in self.pending.values() if s == "buy")

    def affordable_pct(self, equity):
        """Largest whole pct whose spend fits the free BTC balance."""
        free = self.btc - self.reserved_buys()
        if free <= 0 or equity <= 0:
            return 0
        return (free * 100) // equity - 1

    def buy_spend(self, pct, equity):
        spend = (equity * pct) // 100
        return spend if spend <= self.btc - self.reserved_buys() else None

    def sell_qty(self, asset, pct, equity):
        if self.qty[asset] <= 0:
            return None
        want = (equity * pct) // 100
        qty = (want * PBTC) // self.close[asset]
        if qty >= self.qty[asset]:
            qty = self.qty[asset]
        return qty if qty > 0 else None


class Asset:
    """One asset's indicator state (closes, EMAs, Wilder ADX)."""

    def __init__(self):
        self.closes = []
        self.ema_fast = None   # EMA(12)
        self.ema_mid = None    # EMA(24)
        self.ema_slow = None   # EMA(48)
        self.prev_close = None
        self.prev_high = None
        self.prev_low = None
        self.tr = None         # Wilder-smoothed true range (14)
        self.plus_dm = None    # Wilder-smoothed +DM (14)
        self.minus_dm = None   # Wilder-smoothed -DM (14)
        self._tr_count = 0
        self._dx = []
        self.adx = None
        self.held = False
        self.entry_close = None
        self.peak_close = None

    def update(self, o, h, l, c):
        self.closes.append(c)
        for name, n in (("ema_fast", 12), ("ema_mid", 24), ("ema_slow", 48)):
            cur = getattr(self, name)
            k = 2.0 / (n + 1)
            setattr(self, name, c if cur is None else c * k + cur * (1 - k))
        if self.prev_close is not None:
            tr = max(h - l, abs(h - self.prev_close), abs(l - self.prev_close))
            up = h - self.prev_high
            down = self.prev_low - l
            plus = up if (up > 0 and up > down) else 0.0
            minus = down if (down > 0 and down > up) else 0.0
            if self._tr_count < 14:
                self.tr = (self.tr or 0.0) + tr
                self.plus_dm = (self.plus_dm or 0.0) + plus
                self.minus_dm = (self.minus_dm or 0.0) + minus
                self._tr_count += 1
            else:
                self.tr = self.tr - self.tr / 14 + tr
                self.plus_dm = self.plus_dm - self.plus_dm / 14 + plus
                self.minus_dm = self.minus_dm - self.minus_dm / 14 + minus
                if self.tr > 0:
                    di_plus = 100 * self.plus_dm / self.tr
                    di_minus = 100 * self.minus_dm / self.tr
                    if di_plus + di_minus > 0:
                        dx = 100 * abs(di_plus - di_minus) / (di_plus + di_minus)
                        self._dx.append(dx)
                        if len(self._dx) >= 14 and self.adx is None:
                            self.adx = sum(self._dx[-14:]) / 14
                        elif self.adx is not None:
                            self.adx = self.adx - self.adx / 14 + dx / 14
        self.prev_close, self.prev_high, self.prev_low = c, h, l
        if self.held and self.peak_close is not None:
            self.peak_close = max(self.peak_close, c)

    @property
    def n(self):
        return len(self.closes)

    def momentum(self, bars):
        if self.n <= bars:
            return None
        return self.closes[-1] / self.closes[-1 - bars] - 1

    def rising(self):
        """Is the asset in an up-move right now? (breadth signal)"""
        if self.n < WARMUP_BARS:
            return False
        mom = self.momentum(MOM_BARS)
        return (self.closes[-1] > self.ema_mid and mom is not None
                and mom > MOM_MIN)


class Bot:
    def __init__(self):
        self.book = Ledger()
        self.assets = {a: Asset() for a in ASSETS}
        self.peak_equity = PBTC
        self.guarding = False
        self.size_factor = 1.0
        self.step = 0
        self.first_t = None

    def _refresh_guard(self):
        equity = self.book.equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        dd = 1 - equity / self.peak_equity if self.peak_equity else 0.0
        if dd > DD_SELL:
            self.guarding = True
            self.size_factor = 0.5
        elif dd < DD_CLEAR:
            self.guarding = False
            self.size_factor = 1.0
        return dd

    def _sell(self, asset, pct, t, equity):
        qty = self.book.sell_qty(asset, pct, equity)
        if qty is None:
            return HOLD
        self.book.pending[asset] = ("sell", qty, t)
        return {"action": "sell", "pct": pct}

    def decide(self, line):
        try:
            candle = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(candle, dict):
            return HOLD
        asset = candle.get("asset")
        t = candle.get("t")
        open_s, close_s = candle.get("open"), candle.get("close")
        high_s, low_s = candle.get("high"), candle.get("low")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        for s in (open_s, close_s, high_s, low_s):
            if not (isinstance(s, str) and s.isascii() and s.isdigit()
                    and len(s) <= 20):
                return HOLD
        state = self.assets[asset]
        o, h, l, c = int(open_s), int(high_s), int(low_s), int(close_s)
        if self.first_t is None:
            self.first_t = t
        self.step = (t - self.first_t) // STEP_MS
        # An order decided on this asset's previous line filled at this
        # candle's open (or was rejected if the candle came later).
        self.book.resolve(asset, t, o)
        if self.book.qty[asset] > 0 and not state.held:
            state.held = True
            state.entry_close = c
            state.peak_close = c
        if (self.book.qty[asset] <= 0 and state.held
                and asset not in self.book.pending):
            state.held = False
            state.entry_close = None
            state.peak_close = None
        self.book.close[asset] = c
        state.update(float(o), float(h), float(l), float(c))
        dd = self._refresh_guard()
        equity = self.book.equity()
        held = sum(1 for a in ASSETS if self.assets[a].held)

        # Drawdown guard: dump the weakest position once, right away.
        if self.guarding and dd > DD_SELL and held > 0:
            weakest = min(
                (a for a in ASSETS if self.assets[a].held),
                key=lambda a: (self.assets[a].closes[-1]
                               / self.assets[a].entry_close
                               if self.assets[a].entry_close else 1.0))
            if asset == weakest and asset not in self.book.pending:
                return self._sell(asset, 100, t, equity)

        # Exits: slow by design — only a real trend break or the trail.
        if state.held and asset not in self.book.pending:
            leave = False
            if state.n >= 48 and state.ema_fast < state.ema_slow:
                leave = True
            elif (state.peak_close is not None
                    and c < state.peak_close * (1 - TRAIL_PCT)):
                leave = True
            if leave:
                return self._sell(asset, 100, t, equity)
            return HOLD

        # Entries.
        if state.held or asset in self.book.pending:
            return HOLD
        if self.step >= LAST_ENTRY_STEP:
            return HOLD
        if held >= MAX_POSITIONS or dd > DD_BLOCK:
            return HOLD
        if state.n < WARMUP_BARS:
            return HOLD
        if state.n >= 48:
            trending = state.ema_fast > state.ema_slow and c > state.ema_slow
        else:
            trending = state.ema_fast > state.ema_mid and c > state.ema_mid
        if not trending or c <= state.ema_mid:
            return HOLD
        mom = state.momentum(MOM_BARS)
        if mom is None or mom <= MOM_MIN:
            return HOLD
        # Breadth: another asset must be rising too, unless this move is
        # extreme on its own.
        if mom <= LONE_MOM and not any(
                b != asset and self.assets[b].rising() for b in ASSETS):
            return HOLD
        # Fresh 24-candle high.
        if state.n <= DONCHIAN_BARS:
            return HOLD
        if c < max(state.closes[-1 - DONCHIAN_BARS:-1]):
            return HOLD
        # Chop filter: ADX once warm, else a wide-enough 24-candle range.
        if state.adx is not None:
            if state.adx < ADX_MIN:
                return HOLD
        else:
            window = state.closes[-DONCHIAN_BARS:]
            if (max(window) - min(window)) / c < RANGE_MIN:
                return HOLD
        pct = BUY_PCT
        if mom > MOM_STRONG and (state.adx or 0) >= ADX_STRONG:
            pct += STRONG_BONUS
        pct = int(round(pct * self.size_factor))
        pct = max(20, min(SIZE_CAP, pct))
        pct = min(pct, self.book.affordable_pct(equity))
        if pct < 20:
            return HOLD
        if self.book.buy_spend(pct, equity) is None:
            return HOLD
        self.book.pending[asset] = ("buy", (equity * pct) // 100, t)
        return {"action": "buy", "pct": pct}


def main():
    """Answer every stdin line with one decision line, until stdin closes."""
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line),
                             separators=(",", ":")) + "\n")
        out.flush()


main()
