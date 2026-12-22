import streamlit as st

from core import db, identity, ui
from core import market as mk

st.set_page_config(page_title="台股看盤與持股分析", layout="wide")
ui.inject_css()
identity.restore_from_url()

pages = {
    "看盤": [
        st.Page("views/page_market.py", title="個股看盤", default=True),
        st.Page("views/page_watch.py", title="自選看板"),
        st.Page("views/page_screener.py", title="選股篩選"),
        st.Page("views/page_analysis.py", title="個股分析"),
    ],
    "市場": [
        st.Page("views/page_news.py", title="財經新聞"),
        st.Page("views/page_world.py", title="國際情勢"),
        st.Page("views/page_calendar.py", title="配息日程"),
    ],
    "我的": [
        st.Page("views/page_portfolio.py", title="持股管理"),
    ],
}

# ---- 側邊欄:全站共用的股票代號(session_state["symbol"] 是各頁讀取的唯一來源) ----
st.session_state.setdefault("symbol", "2330")


def _on_search():
    code = mk.choice_code(st.session_state.get("_search", ""))
    if code:
        st.session_state["symbol"] = code


def _on_text():
    code = mk.clean_code(st.session_state.get("_symtext", ""))
    if code:
        st.session_state["symbol"] = code


def _on_pick():
    v = st.session_state.get("_pick")
    if v and v != "—":
        st.session_state["symbol"] = mk.choice_code(v)


def _search_box(choices: list[str]) -> None:
    """可以直接打代號或名稱(例如「2330」「台積」),下拉選單會即時縮小範圍。"""
    cur = mk.clean_code(st.session_state["symbol"])
    label = next((c for c in choices if c.split()[0] == cur), cur)
    opts = choices if label in choices else [label] + choices
    st.session_state["_search"] = label  # 其他頁面改了代號時,讓選單跟著更新
    kw = dict(key="_search", on_change=_on_search, placeholder="輸入代號或名稱,例如 2330 或 台積")
    try:  # 新版 Streamlit 可以直接打沒有在清單裡的代號;舊版就只能從清單選
        st.selectbox("搜尋股票", opts, accept_new_options=True, **kw)
    except TypeError:
        st.selectbox("搜尋股票", opts, **kw)


with st.sidebar:
    st.markdown("### 台股看盤")
    choices = mk.stock_choices()
    if choices:
        _search_box(choices)
    else:  # 股票清單抓不到時,退回手動輸入
        st.session_state["_symtext"] = st.session_state["symbol"]
        st.text_input("股票代號", key="_symtext", on_change=_on_text, help="輸入代號,例如 2330、0050、6488(上櫃)")

    mine = list(dict.fromkeys(db.my_symbols() + st.session_state.get("recent", [])))
    if mine:
        labels = [mk.choice_label(c) for c in mine]
        st.selectbox("快速選擇(持股 / 自選 / 最近查詢)", ["—"] + labels, key="_pick", on_change=_on_pick)
    st.divider()
    identity.sidebar()
    ui.theme_selector()
    st.divider()
    ui.disclaimer()

st.navigation(pages).run()
