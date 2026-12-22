"""行情、五檔、籌碼、基本面資料來源(皆為公開免費 API)。

- 歷史 K 線 / 公司資訊 / 國際指數:yfinance
- 五檔報價:臺灣證券交易所 MIS(約 5 秒更新)
- 三大法人、融資融券、月營收、EPS、股利:FinMind(免費,可在 secrets 放 FINMIND_TOKEN 提高額度)
"""
import re
import time
import datetime as dt

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

from core.config import secret

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
UA = {"User-Agent": "Mozilla/5.0 (compatible; StockApp/1.0)"}

_SYMBOLS: dict[str, str] = {}  # 只快取成功的結果


def clean_code(s: str) -> str:
    return re.sub(r"\.(TW|TWO)$", "", (s or "").strip().upper())


def resolve_symbol(code: str):
    """2330 → 2330.TW;上櫃股票 → .TWO;查不到回傳 None。"""
    code = clean_code(code)
    if not code:
        return None
    if code in _SYMBOLS:
        return _SYMBOLS[code]
    for suffix in (".TW", ".TWO"):
        try:
            if not yf.Ticker(code + suffix).history(period="5d").empty:
                _SYMBOLS[code] = code + suffix
                return _SYMBOLS[code]
        except Exception:
            pass
    return None


# ---------------------------------------------------------------- 價量
@st.cache_data(ttl=300, show_spinner=False)
def get_history(code: str, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    sym = resolve_symbol(code)
    if not sym:
        return pd.DataFrame()
    try:
        df = yf.Ticker(sym).history(period=period, interval=interval, auto_adjust=False)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()


@st.cache_data(ttl=1800, show_spinner=False)
def get_info(code: str) -> dict:
    """公司資料:先用 Yahoo,缺的欄位再用 FinMind 公開財報補(雲端主機常被 Yahoo 擋掉 .info)。"""
    from core.fundamentals import build_fallback

    sym = resolve_symbol(code)
    if not sym:
        return {}
    try:
        info = dict(yf.Ticker(sym).info or {})
    except Exception:
        info = {}

    start = (dt.date.today() - dt.timedelta(days=900)).isoformat()
    try:
        rev = get_month_revenue(code)
        yoy = rev["年增率%"].dropna().tail(3).tolist() if not rev.empty else []
        close = get_history(code, "1y")["Close"]
        fb = build_fallback(
            finmind("TaiwanStockPER", code, (dt.date.today() - dt.timedelta(days=30)).isoformat()),
            finmind("TaiwanStockFinancialStatements", code, start),
            finmind("TaiwanStockBalanceSheet", code, start),
            yoy,
            close,
        )
    except Exception:
        fb = {}
    for k, v in fb.items():
        if info.get(k) is None:
            info[k] = v
    return info


# ---------------------------------------------------------------- FinMind
@st.cache_data(ttl=3600, show_spinner=False)
def finmind(dataset: str, code: str = "", start: str = "", end: str = "") -> pd.DataFrame:
    params = {"dataset": dataset}
    if code:
        params["data_id"] = code
    if start:
        params["start_date"] = start
    if end:
        params["end_date"] = end
    token = secret("FINMIND_TOKEN")
    if token:
        params["token"] = token
    try:
        j = requests.get(FINMIND_URL, params=params, headers=UA, timeout=15).json()
        if j.get("status") == 200 and j.get("data"):
            return pd.DataFrame(j["data"])
    except Exception:
        pass
    return pd.DataFrame()


@st.cache_data(ttl=86400, show_spinner=False)
def stock_table() -> pd.DataFrame:
    df = finmind("TaiwanStockInfo")
    if df.empty:
        return df
    return df.drop_duplicates("stock_id").set_index("stock_id")


@st.cache_data(ttl=86400, show_spinner=False)
def stock_choices() -> list[str]:
    """給下拉選單用:「2330 台積電」。可輸入代號或名稱的一部分搜尋。抓不到資料時回傳空清單。"""
    t = stock_table()
    if t.empty or "stock_name" not in t.columns:
        return []
    if "type" in t.columns:
        t = t[t["type"].astype(str).isin(["twse", "tpex"])]
    out = []
    for code, row in t.iterrows():
        code = str(code)
        if re.fullmatch(r"[1-9]\d{3}|00[1-9]\d{1,3}[A-Z]?", code):
            out.append(f"{code} {row['stock_name']}")
    return sorted(out)


@st.cache_data(ttl=86400, show_spinner=False)
def industry_map() -> dict:
    """{(市場, 產業): [代號...]},市場為「上市」「上櫃」。資料來自 FinMind 的股票清單,抓不到回傳空字典。"""
    t = stock_table()
    if t.empty or "industry_category" not in t.columns or "type" not in t.columns:
        return {}
    out: dict = {}
    for code, row in t.iterrows():
        code = str(code)
        mkt = {"twse": "上市", "tpex": "上櫃"}.get(str(row["type"]))
        if not mkt or not re.fullmatch(r"[1-9]\d{3}|00[1-9]\d{1,3}[A-Z]?", code):
            continue
        out.setdefault((mkt, str(row["industry_category"])), []).append(code)
    return out


def choice_code(choice: str) -> str:
    """「2330 台積電」→「2330」;自己打的代號也可以。"""
    parts = (choice or "").strip().split()
    return clean_code(parts[0]) if parts else ""


def choice_label(code: str) -> str:
    code = clean_code(code)
    t = stock_table()
    if not t.empty and code in t.index:
        return f"{code} {t.loc[code, 'stock_name']}"
    return code


def stock_name(code: str) -> str:
    t = stock_table()
    if not t.empty and code in t.index:
        return str(t.loc[code, "stock_name"])
    return get_info(code).get("shortName") or code


def stock_industry(code: str) -> str:
    t = stock_table()
    if not t.empty and code in t.index:
        return str(t.loc[code, "industry_category"])
    return get_info(code).get("sector") or "未分類"


# ---------------------------------------------------------------- 五檔
def _split(v) -> list[str]:
    return [x for x in str(v or "").split("_") if x]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


@st.cache_data(ttl=4, show_spinner=False)
def get_five_levels(code: str) -> dict:
    sym = resolve_symbol(code)
    if not sym:
        return {"error": "找不到這個代號"}
    ex = "otc" if sym.endswith(".TWO") else "tse"
    try:
        s = requests.Session()
        s.headers.update(UA)
        s.get("https://mis.twse.com.tw/stock/index.jsp", timeout=8)
        r = s.get(
            MIS_URL,
            params={"ex_ch": f"{ex}_{code}.tw", "json": 1, "delay": 0, "_": int(time.time() * 1000)},
            timeout=8,
        )
        arr = r.json().get("msgArray") or []
    except Exception as e:
        return {"error": f"即時報價暫時無法取得({type(e).__name__})"}
    if not arr:
        return {"error": "查無即時資料"}
    m = arr[0]
    return {
        "name": m.get("n"),
        "last": _f(m.get("z")),
        "prev": _f(m.get("y")),
        "open": _f(m.get("o")),
        "high": _f(m.get("h")),
        "low": _f(m.get("l")),
        "volume": _f(m.get("v")),
        "limit_up": _f(m.get("u")),
        "limit_down": _f(m.get("w")),
        "time": m.get("t"),
        "date": m.get("d"),
        "asks": list(zip(map(_f, _split(m.get("a"))), map(_f, _split(m.get("f"))))),
        "bids": list(zip(map(_f, _split(m.get("b"))), map(_f, _split(m.get("g"))))),
    }


# ---------------------------------------------------------------- 多檔即時報價(自選看板 / 到價提醒用)
_MIS_SESSION = None


def _mis():
    global _MIS_SESSION
    if _MIS_SESSION is None:
        s = requests.Session()
        s.headers.update(UA)
        s.get("https://mis.twse.com.tw/stock/index.jsp", timeout=8)
        _MIS_SESSION = s
    return _MIS_SESSION


@st.cache_data(ttl=4, show_spinner=False)
def get_quotes(codes: tuple) -> dict:
    """一次查多檔(上市/上櫃都試)。回傳 {代號: {...}};失敗回傳 {"_error": 原因}。"""
    global _MIS_SESSION
    codes = [clean_code(c) for c in codes if c]
    if not codes:
        return {}
    ex_ch = "|".join(f"{ex}_{c}.tw" for c in codes for ex in ("tse", "otc"))
    arr = None
    for _ in range(2):
        try:
            r = _mis().get(MIS_URL, params={"ex_ch": ex_ch, "json": 1, "delay": 0, "_": int(time.time() * 1000)}, timeout=8)
            arr = r.json().get("msgArray") or []
            break
        except Exception:
            _MIS_SESSION = None
    if arr is None:
        return {"_error": "即時報價暫時無法取得"}
    out = {}
    for m in arr:
        c = m.get("c")
        if not c:
            continue
        last, prev = _f(m.get("z")), _f(m.get("y"))
        out[c] = {
            "name": m.get("n"), "last": last, "prev": prev, "open": _f(m.get("o")),
            "high": _f(m.get("h")), "low": _f(m.get("l")), "volume": _f(m.get("v")),
            "time": m.get("t"), "date": m.get("d"),
            "chg": (last - prev) if last is not None and prev else None,
            "chg_pct": ((last / prev - 1) * 100) if last is not None and prev else None,
        }
    return out


def suffix_for(code: str) -> str:
    t = stock_table()
    if not t.empty and code in t.index and "type" in t.columns and str(t.loc[code, "type"]) == "tpex":
        return ".TWO"
    return ".TW"


def _slice_ticker(raw: pd.DataFrame, t: str) -> pd.DataFrame:
    """從 yf.download 的結果取出單一股票的 OHLCV(相容不同版本的欄位排列)。"""
    if isinstance(raw.columns, pd.MultiIndex):
        l0, l1 = raw.columns.get_level_values(0), raw.columns.get_level_values(1)
        if t in l0:
            df = raw[t]
        elif t in l1:
            df = raw.xs(t, axis=1, level=1)
        else:
            return pd.DataFrame()
    else:
        df = raw
    need = ["Open", "High", "Low", "Close", "Volume"]
    if not all(c in df.columns for c in need):
        return pd.DataFrame()
    df = df[need].dropna()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df


@st.cache_data(ttl=600, show_spinner=False)
def get_batch_history(codes: tuple, period: str = "9mo") -> dict:
    """一次下載多檔日線。回傳 {代號: OHLCV DataFrame},抓不到的略過。"""
    codes = [clean_code(c) for c in codes if c]
    if not codes:
        return {}
    tickers = [c + suffix_for(c) for c in codes]
    try:
        raw = yf.download(tickers, period=period, group_by="ticker", progress=False, auto_adjust=False, threads=True)
    except Exception:
        return {}
    out = {}
    for c, t in zip(codes, tickers):
        try:
            df = _slice_ticker(raw, t)
        except Exception:
            df = pd.DataFrame()
        if not df.empty:
            out[c] = df
    return out


# ---------------------------------------------------------------- 籌碼
def get_institutional(code: str, days: int = 60) -> pd.DataFrame:
    """三大法人買賣超(張),欄位:外資 / 投信 / 自營商 / 三大法人。"""
    start = (dt.date.today() - dt.timedelta(days=days * 2)).isoformat()
    df = finmind("TaiwanStockInstitutionalInvestorsBuySell", code, start)
    if df.empty:
        return df
    who = {
        "Foreign_Investor": "外資",
        "Foreign_Dealer_Self": "外資",
        "Investment_Trust": "投信",
        "Dealer_self": "自營商",
        "Dealer_Hedging": "自營商",
    }
    df["who"] = df["name"].map(who)
    df["net"] = (df["buy"] - df["sell"]) / 1000
    p = df.dropna(subset=["who"]).groupby(["date", "who"])["net"].sum().unstack(fill_value=0)
    for col in ("外資", "投信", "自營商"):
        if col not in p:
            p[col] = 0.0
    p["三大法人"] = p[["外資", "投信", "自營商"]].sum(axis=1)
    p.index = pd.to_datetime(p.index)
    return p.sort_index().tail(days)


def get_margin(code: str, days: int = 60) -> pd.DataFrame:
    start = (dt.date.today() - dt.timedelta(days=days * 2)).isoformat()
    df = finmind("TaiwanStockMarginPurchaseShortSale", code, start)
    if df.empty or "MarginPurchaseTodayBalance" not in df:
        return pd.DataFrame()
    out = df[["date", "MarginPurchaseTodayBalance", "ShortSaleTodayBalance"]].copy()
    out.columns = ["date", "融資餘額", "融券餘額"]
    out["date"] = pd.to_datetime(out["date"])
    return out.set_index("date").sort_index().tail(days)


# ---------------------------------------------------------------- 基本面
def get_month_revenue(code: str) -> pd.DataFrame:
    start = (dt.date.today() - dt.timedelta(days=365 * 3)).isoformat()
    df = finmind("TaiwanStockMonthRevenue", code, start)
    if df.empty or "revenue" not in df:
        return pd.DataFrame()
    df = df.sort_values(["revenue_year", "revenue_month"]).reset_index(drop=True)
    df["期間"] = df["revenue_year"].astype(str) + "-" + df["revenue_month"].astype(int).astype(str).str.zfill(2)
    df["年增率%"] = df["revenue"].pct_change(12) * 100
    df["營收(億)"] = df["revenue"] / 1e8
    return df[["期間", "營收(億)", "年增率%"]]


def get_eps(code: str) -> pd.DataFrame:
    start = (dt.date.today() - dt.timedelta(days=365 * 3)).isoformat()
    df = finmind("TaiwanStockFinancialStatements", code, start)
    if df.empty or "type" not in df:
        return pd.DataFrame()
    e = df[df["type"] == "EPS"][["date", "value"]].copy()
    e.columns = ["季底", "EPS"]
    return e.sort_values("季底").reset_index(drop=True)


def get_dividend_events(code: str) -> pd.DataFrame:
    """除息 / 發放日。欄位:symbol, kind, date, detail。"""
    df = finmind("TaiwanStockDividend", code, "2024-01-01")
    rows = []
    if not df.empty:
        for _, r in df.iterrows():
            cash = float(r.get("CashEarningsDistribution") or 0) + float(r.get("CashStatutorySurplus") or 0)
            stock = float(r.get("StockEarningsDistribution") or 0) + float(r.get("StockStatutorySurplus") or 0)
            parts = []
            if cash:
                parts.append(f"現金股利 {cash:.2f} 元")
            if stock:
                parts.append(f"股票股利 {stock:.2f} 元")
            detail = "、".join(parts) or "—"
            for col, kind in (
                ("CashExDividendTradingDate", "除息"),
                ("StockExDividendTradingDate", "除權"),
                ("CashDividendPaymentDate", "現金股利發放"),
            ):
                d = pd.to_datetime(r.get(col), errors="coerce")
                if pd.notna(d):
                    rows.append({"symbol": code, "kind": kind, "date": d.date(), "detail": detail, "cash": cash})
    return pd.DataFrame(rows, columns=["symbol", "kind", "date", "detail", "cash"])


# ---------------------------------------------------------------- 國際
WORLD = {
    "加權指數": "^TWII",
    "S&P 500": "^GSPC",
    "那斯達克": "^IXIC",
    "道瓊工業": "^DJI",
    "費城半導體": "^SOX",
    "日經 225": "^N225",
    "恆生指數": "^HSI",
    "VIX 恐慌指數": "^VIX",
    "美元/台幣": "TWD=X",
    "美國 10 年期殖利率": "^TNX",
    "黃金": "GC=F",
    "原油 WTI": "CL=F",
}


@st.cache_data(ttl=300, show_spinner=False)
def get_world(period: str = "3mo") -> dict:
    try:
        raw = yf.download(
            list(WORLD.values()), period=period, group_by="ticker",
            progress=False, auto_adjust=False, threads=True,
        )
    except Exception:
        return {}
    out = {}
    for name, t in WORLD.items():
        try:
            s = raw[t]["Close"].dropna()
            if len(s) >= 2:
                s.index = pd.to_datetime(s.index).tz_localize(None)
                out[name] = s
        except Exception:
            pass
    return out


@st.cache_data(ttl=900, show_spinner=False)
def get_news(tickers=("^GSPC", "^TWII", "^IXIC"), limit: int = 15) -> list[dict]:
    items, seen = [], set()
    for t in tickers:
        try:
            raw = yf.Ticker(t).news or []
        except Exception:
            raw = []
        for it in raw:
            c = it.get("content", it)
            title = c.get("title")
            if not title or title in seen:
                continue
            seen.add(title)
            url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or c.get("link")
            pub = c.get("pubDate") or c.get("providerPublishTime") or ""
            if isinstance(pub, (int, float)):
                pub = dt.datetime.fromtimestamp(pub).strftime("%Y-%m-%d %H:%M")
            source = (c.get("provider") or {}).get("displayName") or c.get("publisher") or ""
            items.append({"title": title, "url": url, "source": source, "time": str(pub)[:16].replace("T", " ")})
    items.sort(key=lambda x: x["time"], reverse=True)
    return items[:limit]


# ---------------------------------------------------------------- 新聞(只取標題、來源、連結)
NEWS_TOPICS = {
    "台股": "台股",
    "美股": "美股 華爾街",
    "國際財經": "國際財經 聯準會 通膨",
    "半導體與 AI": "半導體 台積電 AI 伺服器",
    "匯率與利率": "新台幣 匯率 利率",
}


def _parse_rss(xml_text: str, limit: int) -> list[dict]:
    """解析 Google News RSS → [{title, url, source, ts}],ts 為台北時間的 datetime。"""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    from zoneinfo import ZoneInfo

    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        if not title:
            continue
        ts = None
        try:
            ts = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(ZoneInfo("Asia/Taipei"))
        except Exception:
            pass
        out.append({"title": title, "url": (it.findtext("link") or "").strip(), "source": source, "ts": ts})
    return out[:limit]


@st.cache_data(ttl=600, show_spinner=False)
def get_news_query(query: str, days: int = 7, limit: int = 40) -> list[dict]:
    """用 Google News RSS 找中文新聞標題。抓不到回傳空清單。"""
    from urllib.parse import quote

    url = (f"https://news.google.com/rss/search?q={quote(f'{query} when:{days}d')}"
           "&hl=zh-TW&gl=TW&ceid=TW:zh-TW")
    try:
        r = requests.get(url, headers=UA, timeout=12)
        r.raise_for_status()
    except Exception:
        return []
    items = _parse_rss(r.text, 100)
    seen, out = set(), []
    for it in sorted(items, key=lambda x: x["ts"].timestamp() if x["ts"] else 0, reverse=True):
        key = it["title"][:24]
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out[:limit]


def get_news_fallback() -> list[dict]:
    """中文新聞抓不到時,退回 Yahoo 的英文標題。"""
    out = []
    for n in get_news():
        try:
            ts = pd.to_datetime(n["time"]).tz_localize("Asia/Taipei") if n["time"] else None
        except Exception:
            ts = None
        out.append({"title": n["title"], "url": n["url"], "source": n["source"], "ts": ts})
    return out
