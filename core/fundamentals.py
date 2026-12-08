"""當 Yahoo 的公司資料(.info)抓不到時,用 FinMind 的資料補出基本面欄位。
只做純計算(不依賴 streamlit),輸入 DataFrame,輸出和 yfinance info 同名的欄位。
注意:這些是用公開財報資料推算的「約略值」,和 Yahoo 的數字可能略有差異。"""
import pandas as pd


def _f(x):
    try:
        v = float(x)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


def _last4(df: pd.DataFrame, typ: str):
    """某財報科目最近 4 季的值;不足 4 季回傳 None。"""
    if df is None or df.empty or "type" not in df:
        return None
    s = df[df["type"] == typ].sort_values("date")["value"].astype(float).tail(4)
    return s if len(s) == 4 else None


def _latest(df: pd.DataFrame, *types):
    if df is None or df.empty or "type" not in df:
        return None
    for t in types:
        s = df[df["type"] == t].sort_values("date")
        if not s.empty:
            v = _f(s["value"].iloc[-1])
            if v:
                return v
    return None


def build_fallback(per_df, fs_df, bs_df, yoy_list, close_1y) -> dict:
    out: dict = {}

    # ---- 估值:本益比、股價淨值比、殖利率(FinMind 的殖利率單位是 %)
    if per_df is not None and not per_df.empty:
        r = per_df.sort_values("date").iloc[-1]
        per, pbr, dy = _f(r.get("PER")), _f(r.get("PBR")), _f(r.get("dividend_yield"))
        if per:  # 0 代表虧損,不顯示
            out["trailingPE"] = per
        if pbr:
            out["priceToBook"] = pbr
        if dy is not None:
            out["_dividendYieldPct"] = dy

    # ---- 獲利能力:最近 4 季合計
    ni4 = None
    rev = _last4(fs_df, "Revenue")
    if rev is not None and rev.sum() > 0:
        total = rev.sum()
        for key, typ in (("grossMargins", "GrossProfit"), ("operatingMargins", "OperatingIncome"),
                         ("profitMargins", "IncomeAfterTaxes")):
            s = _last4(fs_df, typ)
            if s is not None:
                out[key] = s.sum() / total
                if typ == "IncomeAfterTaxes":
                    ni4 = s.sum()
    eps = _last4(fs_df, "EPS")
    if eps is not None:
        out["trailingEps"] = eps.sum()

    # ---- 資產負債
    eq = _latest(bs_df, "Equity", "EquityAttributableToOwnersOfParent")
    liab = _latest(bs_df, "Liabilities")
    ta = _latest(bs_df, "TotalAssets")
    if eq and eq > 0:
        if liab is not None:
            out["debtToEquity"] = liab / eq * 100
        if ni4 is not None:
            out["returnOnEquity"] = ni4 / eq
    if ta and ni4 is not None:
        out["returnOnAssets"] = ni4 / ta

    # ---- 營收成長:近 3 個月年增率平均
    yo = [v for v in (yoy_list or []) if _f(v) is not None]
    if yo:
        out["revenueGrowth"] = sum(yo) / len(yo) / 100

    # ---- 52 週高低
    if close_1y is not None and len(close_1y) > 20:
        out["fiftyTwoWeekHigh"] = float(close_1y.max())
        out["fiftyTwoWeekLow"] = float(close_1y.min())
    return out
