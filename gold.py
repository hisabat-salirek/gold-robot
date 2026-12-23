 import os
import time
import requests

SYMBOL = "GC=F"          # الدهب. بدلو بـ NQ=F إلا بغيتي Nasdaq
HEADERS = {"User-Agent": "Mozilla/5.0"}
RR = 1.5                 # نسبة الربح للمخاطرة المطلوبة
DISCLAIMER = "Avis personnel, pas un conseil financier."


# ---------- الداتا ----------
def fetch(interval, rng):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{SYMBOL}"
           f"?interval={interval}&range={rng}")
    try:
        r = requests.get(url, headers=HEADERS, timeout=20).json()
        res = (r.get("chart") or {}).get("result")
        if not res:
            return []
        res = res[0]
        ts = res.get("timestamp") or []
        q = res["indicators"]["quote"][0]
        rows = []
        for i, t in enumerate(ts):
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            if None in (o, h, l, c):
                continue
            rows.append((t, o, h, l, c))
        return rows
    except Exception as e:
        print("fetch error:", e)
        return []


def ema(vals, n):
    k = 2 / (n + 1)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def atr(rows, n=14):
    trs = []
    for i in range(1, len(rows)):
        h, l, pc = rows[i][2], rows[i][3], rows[i - 1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    t = trs[-n:]
    return sum(t) / len(t)


# ---------- التحليل ----------
def levels(rows):
    """الدعم والمقاومة من آخر 30 شمعة (بدون الشمعة الأخيرة)."""
    prev = rows[-31:-1]
    support = min(x[3] for x in prev)
    resist = max(x[2] for x in prev)
    return support, resist


def signal(rows, htf_up):
    """كيرجع إشارة BUY/SELL إلا تأكد الاتجاه، وإلا None."""
    if len(rows) < 60:
        return None
    closes = [x[4] for x in rows]
    e = ema(closes, 50)
    a = atr(rows)
    zone = max(3.0, 0.5 * a)
    support, resist = levels(rows)
    _, o1, h1, l1, c1 = rows[-1]
    up = c1 > e

    # شراء: اتجاه صاعد فالفريمين + شمعة رجوع خضراء من منطقة الدعم
    if up and htf_up and c1 > o1 and l1 <= support + zone and c1 > support:
        sl = min(support, l1) - 0.5 * a
        risk = c1 - sl
        tp = c1 + RR * risk
        if risk <= 3 * a and tp <= resist:   # ما نشريوش إلا ما كاينش مجال للهدف
            return {"side": "BUY", "entry": c1, "sl": sl, "tp": tp}

    # بيع: اتجاه نازل فالفريمين + شمعة رجوع حمرا من منطقة المقاومة
    if (not up) and (not htf_up) and c1 < o1 and h1 >= resist - zone and c1 < resist:
        sl = max(resist, h1) + 0.5 * a
        risk = sl - c1
        tp = c1 - RR * risk
        if risk <= 3 * a and tp >= support:
            return {"side": "SELL", "entry": c1, "sl": sl, "tp": tp}
    return None


def plan_message(rows, htf_up):
    """خطة الدعم والمقاومة (كتبقى كتصيفط ولو ما كاينش إشارة)."""
    closes = [x[4] for x in rows]
    e = ema(closes, 50)
    a = atr(rows)
    zone = max(3.0, 0.5 * a)
    support, resist = levels(rows)
    c1 = rows[-1][4]
    up = c1 > e
    if c1 > resist:
        return (f"Or: {c1:.2f}\nCassure de la résistance {resist:.2f}\n"
                f"Pas de vente contre la cassure")
    if c1 < support:
        return (f"Or: {c1:.2f}\nCassure du support {support:.2f}\n"
                f"Pas d'achat contre la cassure")
    conf = "confirmée" if up == htf_up else "non confirmée (H1 différente)"
    if up:
        return (f"Or: {c1:.2f}\nTendance: haussière ({conf})\n\n"
                f"Zone d'achat: {support:.2f} - {support + zone:.2f}\n"
                f"Stop Loss: {support - 0.5 * a:.2f}\n"
                f"Résistance: {resist:.2f}")
    return (f"Or: {c1:.2f}\nTendance: baissière ({conf})\n\n"
            f"Zone de vente: {resist - zone:.2f} - {resist:.2f}\n"
            f"Stop Loss: {resist + 0.5 * a:.2f}\n"
            f"Support: {support:.2f}")


def signal_message(s):
    name = "ACHAT OR" if s["side"] == "BUY" else "VENTE OR"
    return (f"{name} (signal confirmé M15 + H1)\n"
            f"Entrée: {s['entry']:.2f}\nStop Loss: {s['sl']:.2f}\n"
            f"Take Profit: {s['tp']:.2f}\n"
            f"Lot: selon votre capital et votre gestion du risque\n{DISCLAIMER}")


# ---------- الإرسال ----------
def send(msg):
    print(msg)
    if os.environ.get("DRY_RUN"):
        return
    token = "".join(os.environ["TELEGRAM_TOKEN"].split())
    chat = "".join(os.environ["TELEGRAM_CHAT_ID"].split())
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": msg}, timeout=20)
    print(r.text)


def main():
    rows = fetch("15m", "5d")
    htf = fetch("60m", "1mo")
    if len(rows) < 70 or len(htf) < 60:
        print("not enough data")
        return
    closed = rows[:-1]          # نحيدو الشمعة اللي مازال ما تسدات
    htf_closed = htf[:-1]

    # السوق سداد؟ (آخر شمعة قديمة)
    if time.time() - closed[-1][0] > 45 * 60:
        print("market closed")
        return

    htf_up = htf_closed[-1][4] > ema([x[4] for x in htf_closed], 50)
    sig_now = signal(closed, htf_up)
    sig_prev = signal(closed[:-1], htf_up)

    # إشارة جديدة فقط (ما كتعاودش نفس الإشارة)
    if sig_now and not (sig_prev and sig_prev["side"] == sig_now["side"]):
        send(signal_message(sig_now))

    # خطة الدعم والمقاومة: مرة فالساعة
    if time.gmtime().tm_min < 15:
        send(plan_message(closed, htf_up))

    print("price", closed[-1][4], "htf_up", htf_up)


if __name__ == "__main__":
    main()
