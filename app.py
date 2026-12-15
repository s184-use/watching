import streamlit as st

from core import db, identity, ui
from core import market as mk

st.set_page_config(page_title="台股看盤與持股分析", page_icon="📈", layout="wide")
ui.inject_css()
identity.restore_from_url()

pages = {
    "看盤": [
        st.Page("views/page_market.py", title="個股看盤", icon="📈", default=True),
        st.Page("views/page_watch.py", title="自選看板", icon="👀"),
        st.Page("views/page_screener.py", title="選股篩選", icon="🧭"),
        st.Page("views/page_analysis.py", title="個股分析", icon="🔍"),
    ],
    "市場": [
        st.Page("views/page_world.py", title="國際情勢", icon="🌏"),
        st.Page("views/page_calendar.py", title="配息日程", icon="🗓️"),
    ],
    "我的": [
        st.Page("views/page_portfolio.py", title="持股管理", icon="💼"),
        st.Page("views/page_alerts.py", title="到價提醒", icon="🔔"),
    ],
}

# ---- 側邊欄:全站共用的股票代號 ----
st.session_state.setdefault("symbol", "2330")


def _pick():
    v = st.session_state.get("_pick")
    if v and v != "—":
        st.session_state["symbol"] = v


@st.fragment(run_every=10 if ui.is_trading_time() else None)
def alert_watcher():
    """到價提醒檢查:網頁開著才會執行;每個提醒在一次連線中只跳一次。"""
    import time

    if not identity.current() or not db.configured():
        return
    cache = st.session_state.get("alerts_cache")
    if cache is None or time.time() - cache["t"] > 60:
        try:
            df = db.list_alerts()
        except db.DBError:
            df = None
        cache = {"t": time.time(), "df": df}
        st.session_state["alerts_cache"] = cache
    df = cache["df"]
    if df is None or df.empty:
        return
    quotes = mk.get_quotes(tuple(sorted(set(df["symbol"]))))
    fired = st.session_state.setdefault("alerts_fired", set())
    for a in df.itertuples():
        last = (quotes.get(a.symbol) or {}).get("last")
        if last is None or a.id in fired:
            continue
        hit = last >= a.price if a.direction == ">=" else last <= a.price
        if hit:
            fired.add(a.id)
            word = "漲到" if a.direction == ">=" else "跌到"
            st.toast(f"{a.symbol} {mk.stock_name(a.symbol)} 現價 {last:,.2f},已{word} {a.price:,.2f}", icon="🔔")


with st.sidebar:
    st.markdown("### 📈 台股看盤")
    st.text_input("股票代號", key="symbol", help="輸入代號,例如 2330、0050、6488(上櫃)")
    options = list(dict.fromkeys(db.my_symbols() + st.session_state.get("recent", [])))
    if options:
        st.selectbox("快速選擇(持股/自選/最近查詢)", ["—"] + options, key="_pick", on_change=_pick)
    st.divider()
    identity.sidebar()
    alert_watcher()
    st.divider()
    ui.disclaimer()

st.navigation(pages).run()
