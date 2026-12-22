"""持股健康度:個股(技術/籌碼/基本)+ 組合(分散度)。分數越高越健康,僅為量化參考。"""
import pandas as pd
import streamlit as st

from core import market as mk
from core.indicators import add_indicators, tech_summary


def _lin(x, x0, x1, y0, y1):
    """把 x 從 [x0, x1] 線性對應到 [y0, y1],超出範圍就取端點。"""
    if x1 == x0:
        return y1
    t = max(0.0, min(1.0, (x - x0) / (x1 - x0)))
    return y0 + (y1 - y0) * t


def fundamental_score(info: dict):
    """基本面:五個指標各 0–20 分、線性給分(沒有斷崖);缺資料的指標不計入,分數會依可用項目換算成 100 分。"""
    pts, avail, notes = 0.0, 0, []

    pe = info.get("trailingPE")
    if pe is not None:
        avail += 1
        if pe <= 0:
            notes.append("目前虧損,本益比不適用(估值項 0 分)")
        else:
            pts += _lin(pe, 12, 35, 20, 4)  # ≤12 倍滿分,≥35 倍只剩 4 分
            notes.append(f"本益比 {pe:.1f} 倍({'偏低' if pe <= 15 else '合理' if pe <= 25 else '偏高'})")

    pm = info.get("profitMargins")
    if pm is not None:
        avail += 1
        pts += _lin(pm, 0, 0.25, 0, 20)  # 淨利率 25% 以上滿分
        notes.append(f"淨利率 {pm * 100:.1f}%")

    roe = info.get("returnOnEquity")
    if roe is not None:
        avail += 1
        pts += _lin(roe, 0, 0.20, 0, 20)  # ROE 20% 以上滿分
        notes.append(f"ROE {roe * 100:.1f}%")

    rg = info.get("revenueGrowth")
    if rg is not None:
        avail += 1
        pts += _lin(rg, -0.10, 0.30, 0, 20)  # 年增 −10% 為 0 分、+30% 以上滿分
        notes.append(f"營收年增 {rg * 100:+.1f}%")

    de = info.get("debtToEquity")
    if de is not None:
        avail += 1
        pts += _lin(de, 50, 200, 20, 0)  # 負債權益比 ≤50% 滿分、≥200% 0 分
        notes.append(f"負債權益比 {de:.0f}%")

    if avail == 0:
        return None, ["基本面資料不足"]
    return round(pts / (20 * avail) * 100), notes


def chip_score(code: str):
    """籌碼面:看法人買賣超「占成交量的比例」,而不是只看買超或賣超。
    近 5 日占量 ±10% 為滿分/0 分(權重 60%),近 20 日占量 ±20% 為滿分/0 分(權重 40%)。"""
    p = mk.get_institutional(code, 45)
    hist = mk.get_history(code, "3mo")
    if p.empty or hist.empty:
        return None, ["籌碼資料不足"]
    common = p.index.intersection(hist.index)
    if len(common) < 5:
        return None, ["法人資料與成交量對不上,無法計算比例"]

    def ratio(n: int):
        idx = common[-min(n, len(common)):]
        net = float(p.loc[idx, "三大法人"].sum())
        vol = float(hist.loc[idx, "Volume"].sum()) / 1000  # 股 → 張
        return net, (net / vol * 100 if vol else 0.0), len(idx)

    net5, r5, n5 = ratio(5)
    net20, r20, n20 = ratio(20)
    s5 = max(0.0, min(100.0, 50 + r5 * 5))
    s20 = max(0.0, min(100.0, 50 + r20 * 2.5))
    score = round(0.6 * s5 + 0.4 * s20)

    t5 = p.loc[common[-min(5, len(common)):]].sum()
    notes = [
        f"近 {n5} 日三大法人{'買超' if net5 > 0 else '賣超'} {abs(net5):,.0f} 張,占成交量 {r5:+.1f}%",
        f"近 {n20} 日三大法人{'買超' if net20 > 0 else '賣超'} {abs(net20):,.0f} 張,占成交量 {r20:+.1f}%",
        f"近 5 日外資 {t5['外資']:+,.0f} 張、投信 {t5['投信']:+,.0f} 張",
    ]
    return score, notes


@st.cache_data(ttl=1800, show_spinner=False)
def stock_health(code: str) -> dict:
    hist = mk.get_history(code, "1y")
    tech = tech_summary(add_indicators(hist)) if not hist.empty else {"score": None, "notes": []}
    f_score, f_notes = fundamental_score(mk.get_info(code))
    c_score, c_notes = chip_score(code)

    parts = {"tech": (tech["score"], 0.4), "chip": (c_score, 0.3), "fund": (f_score, 0.3)}
    avail = {k: v for k, v in parts.items() if v[0] is not None}
    total = None
    if avail:
        w = sum(v[1] for v in avail.values())
        total = round(sum(s * wt for s, wt in avail.values()) / w)
    got = [v for v in (tech["score"], c_score, f_score) if v is not None]
    return {
        "spread": (max(got) - min(got)) if len(got) >= 2 else 0,
        "score": total, "tech": tech["score"], "chip": c_score, "fund": f_score,
        "tech_notes": tech["notes"], "chip_notes": c_notes, "fund_notes": f_notes,
        "price": float(hist["Close"].iloc[-1]) if not hist.empty else None,
    }


def portfolio_health(holdings: pd.DataFrame, progress=None) -> dict:
    """holdings 欄位:symbol, shares, cost(每股成本)。"""
    rows = []
    n = len(holdings)
    for i, h in enumerate(holdings.itertuples(), 1):
        hs = stock_health(h.symbol)
        price = hs["price"]
        value = (price or 0) * h.shares
        cost_total = h.cost * h.shares
        rows.append({
            "symbol": h.symbol, "name": mk.stock_name(h.symbol), "industry": mk.stock_industry(h.symbol),
            "shares": h.shares, "cost": h.cost, "price": price, "value": value, "cost_total": cost_total,
            "pnl_pct": (price / h.cost - 1) * 100 if price and h.cost else None,
            "health": hs["score"], "tech": hs["tech"], "chip": hs["chip"], "fund": hs["fund"],
            "detail": hs,
        })
        if progress:
            progress.progress(i / n, text=f"分析 {h.symbol} ({i}/{n})")
    df = pd.DataFrame(rows)
    total_value = df["value"].sum()
    df["weight"] = df["value"] / total_value * 100 if total_value else 0

    # 分散度(滿分 100)
    top = df["weight"].max() if total_value else 100
    div, div_notes = 0, []
    if top <= 30:
        div += 40; div_notes.append(f"單一持股最高占 {top:.0f}%,集中度低")
    elif top <= 50:
        div += 25; div_notes.append(f"單一持股最高占 {top:.0f}%,略為集中")
    else:
        div += 10; div_notes.append(f"單一持股最高占 {top:.0f}%,過度集中")
    cnt = len(df)
    div += 30 if cnt >= 5 else 20 if cnt >= 3 else 8
    div_notes.append(f"持有 {cnt} 檔")
    inds = df["industry"].nunique()
    div += 30 if inds >= 3 else 18 if inds == 2 else 8
    div_notes.append(f"涵蓋 {inds} 個產業")

    valid = df.dropna(subset=["health"])
    weighted = (valid["health"] * valid["value"]).sum() / valid["value"].sum() if not valid.empty and valid["value"].sum() else None
    overall = round(weighted * 0.7 + div * 0.3) if weighted is not None else None

    warnings = []
    for r in df.itertuples():
        if r.health is not None and r.health < 50:
            warnings.append(f"{r.symbol} {r.name} 健康度偏低({r.health} 分)")
        if r.weight > 40 and cnt > 1:
            warnings.append(f"{r.symbol} {r.name} 占組合 {r.weight:.0f}%,比重偏高")
        if r.pnl_pct is not None and r.pnl_pct <= -20:
            warnings.append(f"{r.symbol} {r.name} 未實現虧損 {r.pnl_pct:.1f}%")
    return {"overall": overall, "diversification": div, "div_notes": div_notes,
            "weighted": round(weighted) if weighted is not None else None, "table": df, "warnings": warnings}
