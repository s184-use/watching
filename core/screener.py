"""選股篩選(只用價量技術條件,純運算、不依賴 streamlit)。

注意:篩選只看技術面;籌碼與基本面需要逐檔呼叫資料來源,檔數多時太慢,所以不納入。"""
import numpy as np
import pandas as pd

from core.indicators import add_indicators, cross, tech_summary

# 範例清單:常見的大型股、熱門中小型股與 ETF,**不是**任何指數的正式成分股,會過時,請依需要自行修改。
# 代號若已下市或改名,掃描時會自動略過並列在「抓不到資料」。
SAMPLE_GROUPS = {
    "半導體與電子": [
        "2330", "2454", "2303", "3711", "2379", "3034", "2408", "3443", "3661", "6415",
        "5269", "6488", "3105", "8046", "3037", "2368", "3189", "2449", "6239", "2337",
        "2344", "3529", "8299", "4966", "3680", "3131", "3583", "3260", "3653", "6515",
    ],
    "電腦與零組件": [
        "2317", "2382", "2357", "2353", "3231", "6669", "2324", "4938", "2356", "2376",
        "2377", "3017", "3324", "2345", "2301", "2308", "2327", "2360", "2395", "3008",
        "2474", "3406", "8069", "2409", "3481", "1590", "2049", "1560",
    ],
    "金融": [
        "2881", "2882", "2891", "2886", "2884", "2885", "2892", "5880", "2880", "2883",
        "2890", "2887", "2801", "2834", "5876", "2812", "2889", "6005", "5871",
    ],
    "傳產與民生": [
        "1301", "1303", "1326", "1101", "1102", "2002", "1216", "1210", "2912", "9910",
        "9904", "1402", "1476", "2207", "2105", "2201", "2101", "1605", "1513", "1519",
        "1504", "1503", "1795", "1707", "1722", "9945", "2542", "2915", "6505",
    ],
    "電信與航運": ["2412", "3045", "4904", "2603", "2609", "2615", "2618", "2610"],
    "ETF": [
        "0050", "0056", "006208", "00878", "00919", "00929", "00940", "00713", "00881", "00892",
    ],
}
SAMPLE_UNIVERSE = list(dict.fromkeys(c for g in SAMPLE_GROUPS.values() for c in g))

MAX_UNIVERSE = 300  # 一次最多掃幾檔(越多越慢,Yahoo 也可能限流)
CHUNK = 40  # 每批下載幾檔

BOOL_CONDS = {
    "站上20日線": "收盤在 20 日線之上",
    "多頭排列": "5 日線 > 20 日線 > 60 日線",
    "MACD柱為正": "MACD 柱狀體大於 0",
    "KD黃金交叉(近3日)": "近 3 日 K 值上穿 D 值",
    "均線黃金交叉(近3日)": "近 3 日 5 日線上穿 20 日線",
    "突破60日高": "收盤高於前 60 日最高價",
}


def compute_row(df: pd.DataFrame) -> dict | None:
    """單一股票的日線 → 篩選用指標。資料不足(< 65 根)回傳 None。"""
    if df is None or len(df) < 65:
        return None
    d = add_indicators(df)
    x, prev = d.iloc[-1], d.iloc[-2]
    if pd.isna(x["MA60"]) or not prev["Close"]:
        return None
    ts = tech_summary(d)
    kd_up, _ = cross(d["K"], d["D"])
    ma_up, _ = cross(d["MA5"], d["MA20"])
    high60 = d["High"].iloc[-61:-1].max()
    return {
        "收盤": float(x["Close"]),
        "漲跌幅%": float((x["Close"] / prev["Close"] - 1) * 100),
        "量比": float(x["Volume"] / x["VMA20"]) if x["VMA20"] and x["VMA20"] == x["VMA20"] else np.nan,
        "RSI": float(x["RSI"]),
        "K": float(x["K"]),
        "D": float(x["D"]),
        "MA20乖離%": float((x["Close"] / x["MA20"] - 1) * 100),
        "近20日漲幅%": float((x["Close"] / d["Close"].iloc[-21] - 1) * 100) if len(d) > 21 else np.nan,
        "站上20日線": bool(x["Close"] > x["MA20"]),
        "多頭排列": bool(x["MA5"] > x["MA20"] > x["MA60"]),
        "MACD柱為正": bool(x["MACD_hist"] > 0),
        "KD黃金交叉(近3日)": bool(kd_up.tail(3).any()),
        "均線黃金交叉(近3日)": bool(ma_up.tail(3).any()),
        "突破60日高": bool(x["Close"] > high60),
        "技術分數": ts["score"],
    }


def scan(data: dict, names: dict | None = None) -> pd.DataFrame:
    """data: {代號: 日線 DataFrame}。回傳每檔一列的表(資料不足的略過)。"""
    rows = []
    for code, df in data.items():
        try:
            r = compute_row(df)
        except Exception:
            r = None
        if r is None:
            continue
        rows.append({"代號": code, "名稱": (names or {}).get(code, code), **r})
    return pd.DataFrame(rows)


def apply_filters(df: pd.DataFrame, bools: list[str], rsi=(0, 100), vol_min=0.0, ret20=(-100, 1000), score_min=0) -> pd.DataFrame:
    if df.empty:
        return df
    m = pd.Series(True, index=df.index)
    for k in bools:
        m &= df[k]
    m &= df["RSI"].between(rsi[0], rsi[1])
    m &= df["量比"].fillna(0) >= vol_min
    m &= df["近20日漲幅%"].fillna(0).between(ret20[0], ret20[1])
    m &= df["技術分數"].fillna(0) >= score_min
    return df[m].sort_values("技術分數", ascending=False)
