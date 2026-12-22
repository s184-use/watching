import streamlit as st

from core import market as mk
from core import ui

ui.page_title("財經新聞", "只顯示標題、來源與時間,點標題會開啟原網站(新聞內容版權屬原發布單位)")

PAGE = 15
topics = list(mk.NEWS_TOPICS) + ["我的股票"]
topic = st.radio("分類", topics, horizontal=True, label_visibility="collapsed")

if topic == "我的股票":
    cur = mk.clean_code(st.session_state.get("symbol") or "2330")
    name = mk.stock_name(cur)
    st.caption(f"目前查詢:{cur} {name}(在左側搜尋框換股票,這裡就會跟著換)")
    query = f"{name} {cur}" if name != cur else cur
else:
    query = mk.NEWS_TOPICS[topic]

c1, c2 = st.columns([3, 1])
kw = c1.text_input("在結果中搜尋關鍵字", placeholder="例如:法說會、除息、財報", label_visibility="collapsed")
days = c2.selectbox("時間範圍", [1, 3, 7, 14], index=2, format_func=lambda d: "今天" if d == 1 else f"近 {d} 天",
                    label_visibility="collapsed")

with st.spinner("載入新聞…"):
    items = mk.get_news_query(query, days)
note = ""
if not items and topic != "我的股票":
    items = mk.get_news_fallback()
    note = "中文新聞暫時抓不到,改顯示英文標題(來源:Yahoo)。"
if kw.strip():
    items = [n for n in items if kw.strip().lower() in n["title"].lower() or kw.strip().lower() in n["source"].lower()]

if not items:
    st.info("沒有找到符合的新聞。可以換個分類、拉長時間範圍,或稍後再試。")
    st.stop()
if note:
    st.caption(note)

# 換分類 / 條件時,顯示筆數回到第一頁
sig = (topic, query, days, kw)
if st.session_state.get("_news_sig") != sig:
    st.session_state["_news_sig"] = sig
    st.session_state["_news_n"] = PAGE
n_show = st.session_state.get("_news_n", PAGE)

def _esc(t: str) -> str:
    """避免標題裡的符號被當成 Markdown 語法。"""
    for ch in "\\`*_{}[]<>#|~":
        t = t.replace(ch, "\\" + ch)
    return t


for n in items[:n_show]:
    with st.container(border=True):
        meta = " · ".join(x for x in (n["source"], ui.ago(n["ts"])) if x)
        st.markdown(f"[{_esc(n['title'])}]({n['url']})" if n["url"] else _esc(n["title"]))
        if meta:
            st.caption(meta)

left = len(items) - n_show
st.write("")
if left > 0:
    if st.button(f"顯示更多(還有 {left} 則)"):
        st.session_state["_news_n"] = n_show + PAGE
        st.rerun()
else:
    st.caption(f"共 {len(items)} 則")
ui.disclaimer()
