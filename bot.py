"""Conservative paper-trading bot for predicted.gg (make.fun week-01 races).

Reads PREDICTED_API_KEY and COMMIT8 from the environment. State (order
counter, last run) lives in a JSON file next to this script / STATE_FILE.
No secrets in the repository.
"""
import json, os, subprocess, sys, time

API = "https://api.predicted.gg"
KEY = os.environ["PREDICTED_API_KEY"]
COMMIT8 = os.environ["COMMIT8"]
STATE_FILE = os.environ.get("STATE_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"))

def api(method, path, body=None):
    for attempt in range(4):
        cmd = ["curl", "-sS", "-m", "25", "-X", method, API + path,
               "-H", "User-Agent: Muse-bot/1.0",
               "-H", "Authorization: Bearer " + KEY, "-w", "\n%{http_code}"]
        if body is not None:
            cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        out = p.stdout.rsplit("\n", 1)
        if len(out) == 2 and out[1].strip().isdigit():
            try:
                return int(out[1]), json.loads(out[0]) if out[0] else {}
            except Exception:
                return int(out[1]), {}
        time.sleep(2)
    return 0, {}

def load_state():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {"n": 0, "bought": []}

def save_state(s):
    json.dump(s, open(STATE_FILE, "w"))

def order(state, symbol, asset_class, side, **kw):
    state["n"] += 1
    body = {"client_order_id": f"mf1.{COMMIT8}.{state['n']}", "symbol": symbol,
            "asset_class": asset_class, "side": side, "type": kw.pop("type", "market"),
            "time_in_force": "gtc"}
    body.update(kw)
    code, data = api("POST", "/v1/orders", body)
    print(body["client_order_id"], side, symbol, kw, "->", code,
          data.get("order", {}).get("status") if isinstance(data, dict) else data)
    save_state(state)
    return code, data

def equity():
    _, d = api("GET", "/v1/account")
    return float(d.get("equity", 100000))

def positions():
    _, d = api("GET", "/v1/positions")
    return d.get("items", [])

# Buy diversified high-probability contracts (observed fill price 0.88-0.97)
# that resolve soon, in small size, and hold. Prices are discovered from the
# venue's public fill feed; orders are limit orders capped at 0.98.
MAX_POSITIONS = 14
SIZE_USD = 1200.0        # ~1.2% of starting equity per contract

def candidates():
    _, d = api("GET", "/v1/feed?limit=200")
    seen = {}
    for it in d.get("items", []):
        p = it.get("payload", {})
        inst = p.get("instrument", {})
        if inst.get("asset_class") != "prediction" or p.get("type") != "order.filled":
            continue
        price = float(p.get("fill", {}).get("price", 0))
        sym = inst.get("symbol", "")
        if 0.88 <= price <= 0.97 and sym not in seen:
            seen[sym] = price
    return seen

def main():
    state = load_state()
    held = {p.get("symbol") for p in positions()}
    print(f"equity={equity():.2f} held={len(held)}")
    if len(held) >= MAX_POSITIONS:
        return
    for sym, price in candidates().items():
        if sym in held or sym in state.get("bought", []):
            continue
        qty = max(5, int(SIZE_USD / price))
        limit = int(min(price + 0.005, 0.98) * 100) / 100  # 0.01 price grid
        code, _ = order(state, sym, "prediction", "buy", type="limit",
                        qty=str(qty), limit_price=str(limit), position_effect="open")
        state.setdefault("bought", []).append(sym)  # never retry same symbol
        save_state(state)
        return  # at most one new position per run

if __name__ == "__main__":
    main()
