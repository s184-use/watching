"""雲端資料存取:直接呼叫 Supabase 的 REST 介面(不用 supabase 套件)。

資料隔離方式:每個請求都帶 `x-owner` 標頭(= identity.owner() 的雜湊金鑰),
資料表的 Row Level Security 只允許讀寫 owner 等於該標頭的資料(SQL 見 README)。
資料都在雲端,學校電腦重灌、換電腦都不會遺失。
"""
import pandas as pd
import requests
import streamlit as st

from core import identity
from core.config import secret

TIMEOUT = 12
T_HOLD, T_WATCH, T_ALERT = "pf_holdings", "pf_watchlist", "pf_alerts"


class DBError(Exception):
    pass


def configured() -> bool:
    return bool(secret("SUPABASE_URL") and secret("SUPABASE_ANON_KEY"))


def _headers(owner: str, extra: dict | None = None) -> dict:
    key = secret("SUPABASE_ANON_KEY")
    h = {"apikey": key, "Content-Type": "application/json", "x-owner": owner}
    if key.startswith("eyJ"):  # 舊版 JWT 格式金鑰才需要 Authorization;新版 sb_publishable_ 只放 apikey
        h["Authorization"] = f"Bearer {key}"
    if extra:
        h.update(extra)
    return h


def _req(method: str, table: str, *, params=None, body=None, prefer: str | None = None):
    if not configured():
        raise DBError("尚未設定資料庫(SUPABASE_URL / SUPABASE_ANON_KEY)")
    owner = identity.owner()
    if not owner:
        raise DBError("尚未輸入名稱")
    url = secret("SUPABASE_URL").rstrip("/") + f"/rest/v1/{table}"
    extra = {"Prefer": prefer} if prefer else None
    try:
        r = requests.request(method, url, params=params, json=body, headers=_headers(owner, extra), timeout=TIMEOUT)
    except requests.RequestException as e:
        raise DBError(f"連不上資料庫:{type(e).__name__}") from e
    if not r.ok:
        raise DBError(f"資料庫回應錯誤 {r.status_code}:{r.text[:300]}")
    if not r.text:
        return []
    try:
        return r.json()
    except ValueError:
        return []


def _owner_filter() -> dict:
    return {"owner": f"eq.{identity.owner()}"}


def ping() -> str | None:
    """連線自我檢查:成功回傳 None,失敗回傳原因。"""
    try:
        _req("GET", T_HOLD, params={**_owner_filter(), "select": "id", "limit": "1"})
        return None
    except DBError as e:
        return str(e)


# ---------------------------------------------------------------- 持股
HOLD_COLS = ["id", "symbol", "shares", "cost", "note", "created_at"]


def list_holdings() -> pd.DataFrame:
    rows = _req("GET", T_HOLD, params={**_owner_filter(), "select": ",".join(HOLD_COLS), "order": "created_at.asc"})
    df = pd.DataFrame(rows, columns=HOLD_COLS)
    for c in ("shares", "cost"):
        df[c] = pd.to_numeric(df[c])
    return df


def add_holding(symbol: str, shares: float, cost: float, note: str = "") -> None:
    _req("POST", T_HOLD, body={"owner": identity.owner(), "symbol": symbol, "shares": shares, "cost": cost, "note": note})
    invalidate()


def update_holding(hid: int, shares: float, cost: float, note: str) -> None:
    _req("PATCH", T_HOLD, params={"id": f"eq.{hid}", **_owner_filter()}, body={"shares": shares, "cost": cost, "note": note})


def delete_holding(hid: int) -> None:
    _req("DELETE", T_HOLD, params={"id": f"eq.{hid}", **_owner_filter()})
    invalidate()


# ---------------------------------------------------------------- 自選股
def list_watchlist() -> list[str]:
    rows = _req("GET", T_WATCH, params={**_owner_filter(), "select": "symbol", "order": "created_at.asc"})
    return [r["symbol"] for r in rows]


def add_watch(symbol: str) -> None:
    _req("POST", T_WATCH, params={"on_conflict": "owner,symbol"},
         body={"owner": identity.owner(), "symbol": symbol}, prefer="resolution=ignore-duplicates")
    invalidate()


def remove_watch(symbol: str) -> None:
    _req("DELETE", T_WATCH, params={"symbol": f"eq.{symbol}", **_owner_filter()})
    invalidate()


# ---------------------------------------------------------------- 到價提醒
ALERT_COLS = ["id", "symbol", "direction", "price", "note", "created_at"]


def list_alerts() -> pd.DataFrame:
    rows = _req("GET", T_ALERT, params={**_owner_filter(), "select": ",".join(ALERT_COLS), "order": "created_at.asc"})
    df = pd.DataFrame(rows, columns=ALERT_COLS)
    df["price"] = pd.to_numeric(df["price"])
    return df


def add_alert(symbol: str, direction: str, price: float, note: str = "") -> None:
    if direction not in (">=", "<="):
        raise DBError("條件只能是 >= 或 <=")
    _req("POST", T_ALERT, body={"owner": identity.owner(), "symbol": symbol, "direction": direction,
                                "price": price, "note": note})
    st.session_state.pop("alerts_cache", None)


def delete_alert(aid: int) -> None:
    _req("DELETE", T_ALERT, params={"id": f"eq.{aid}", **_owner_filter()})
    st.session_state.pop("alerts_cache", None)


# ---------------------------------------------------------------- 快取輔助
def invalidate() -> None:
    st.session_state.pop("my_symbols", None)


def my_symbols() -> list[str]:
    """持股 + 自選(快速選擇用),快取在 session。"""
    if not identity.current() or not configured():
        return []
    if "my_symbols" not in st.session_state:
        try:
            syms = list(dict.fromkeys(list_holdings()["symbol"].tolist() + list_watchlist()))
        except DBError:
            syms = []
        st.session_state["my_symbols"] = syms
    return st.session_state["my_symbols"]
