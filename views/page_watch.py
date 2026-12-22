import streamlit as st

from core import db, identity, ui
from core import market as mk

ui.page_title("自選看板", "同時看多檔股票的即時報價與近 3 個月走勢")

me = identity.current()
persist = bool(me) and db.configured()
MAX_WATCH = 20

# ---------------------------------------------------------------- 清單來源
if persist:
    try:
        codes = db.list_watchlist()
    except db.DBError as e:
        st.error(f"讀取自選股失敗:{e}")
        st.stop()
else:
    codes = st.session_state.setdefault("tmp_watch", ["2330", "0050"])
    st.info("目前是**暫存清單**(重新整理就會消失)。在左側「我的資料」輸入名稱,就能把自選股存到雲端。")

# ---------------------------------------------------------------- 新增 / 移除
choices = mk.stock_choices()
c1, c2 = st.columns([3, 1])
if choices:
    picked = c1.selectbox("加入股票", choices, index=None, key="watch_add",
                          placeholder="輸入代號或名稱,例如 2454 或 聯發科", label_visibility="collapsed")
    new = mk.choice_code(picked) if picked else ""
else:  # 股票清單抓不到時,退回手動輸入
    new = c1.text_input("加入股票代號", placeholder="例如 2454", label_visibility="collapsed")
if c2.button("加入", use_container_width=True) and new:
    code = mk.clean_code(new)
    if len(codes) >= MAX_WATCH:
        st.error(f"最多 {MAX_WATCH} 檔")
    elif code in codes:
        st.warning("已經在清單裡了")
    elif not mk.resolve_symbol(code):
        st.error(f"找不到代號「{code}」")
    else:
        if persist:
            try:
                db.add_watch(code)
            except db.DBError as e:
                st.error(str(e))
                st.stop()
        else:
            codes.append(code)
        st.session_state.pop("watch_add", None)
        st.rerun()

if not codes:
    st.caption("清單是空的,先加入一檔。")
    st.stop()

with st.expander("移除股票"):
    rm = st.multiselect("選擇要移除的股票", codes, format_func=lambda c: f"{c} {mk.stock_name(c)}")
    if st.button("移除所選") and rm:
        if persist:
            try:
                for c in rm:
                    db.remove_watch(c)
            except db.DBError as e:
                st.error(str(e))
                st.stop()
        else:
            for c in rm:
                codes.remove(c)
        st.rerun()

# ---------------------------------------------------------------- 看板(盤中每 5 秒更新)
closes = {c: df["Close"] for c, df in mk.get_batch_history(tuple(codes), "3mo").items()}


def _metric(col, label, value, delta=None, series=None, **kw):
    """新版 Streamlit 有框線與迷你走勢圖;舊版沒有就自動退回基本樣式。"""
    try:
        extra = {"chart_data": series, "chart_type": "line"} if series else {}
        col.metric(label, value, delta, border=True, **extra, **kw)
    except TypeError:
        col.metric(label, value, delta, **kw)


def card(col, code, q):
    name = (q or {}).get("name") or mk.stock_name(code)
    label = f"{name} {code}"
    if not q or q.get("last") is None:
        _metric(col, label, "—", "尚無成交", delta_color="off")
        return
    delta = f"{q['chg']:+.2f} ({q['chg_pct']:+.2f}%)" if q.get("chg") is not None else None
    series = closes.get(code)
    series = series.tolist() if series is not None and len(series) > 5 else None
    _metric(col, label, ui.num(q["last"]), delta, series=series, delta_color="inverse")


@st.fragment(run_every=5 if ui.is_trading_time() else None)
def board():
    quotes = mk.get_quotes(tuple(codes))
    if quotes.get("_error"):
        st.warning(quotes["_error"])
        return
    per_row = 4
    for i in range(0, len(codes), per_row):
        cols = st.columns(per_row)
        for col, code in zip(cols, codes[i:i + per_row]):
            card(col, code, quotes.get(code))
    any_q = next((q for q in quotes.values() if isinstance(q, dict)), None)
    stamp = f"{any_q.get('date', '')} {any_q.get('time', '')}".strip() if any_q else ""
    st.caption(f"{stamp} · 來源:臺灣證券交易所 MIS" + ("" if ui.is_trading_time() else " · 目前非交易時段,顯示最後一筆資料"))


board()
ui.disclaimer()
