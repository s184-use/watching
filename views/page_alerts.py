import streamlit as st

from core import db, identity, ui
from core import market as mk

identity.require()
ui.page_title("到價提醒", "設定價格,網頁開著時,到價會跳出通知")
st.warning("提醒只在**這個網頁開著**時才會檢查、跳出通知;關掉網頁或電腦休眠就不會通知。盤中約每 10 秒檢查一次。")

try:
    alerts = db.list_alerts()
except db.DBError as e:
    st.error(f"讀取提醒失敗:{e}")
    st.stop()

# ---------------------------------------------------------------- 新增
with st.form("add_alert", clear_on_submit=True):
    c1, c2, c3 = st.columns([1.2, 1.2, 1.2])
    code = c1.text_input("股票代號", value=st.session_state.get("symbol", ""))
    direction = c2.selectbox("條件", [">=", "<="], format_func=lambda d: "漲到 ≥" if d == ">=" else "跌到 ≤")
    price = c3.number_input("價格", min_value=0.01, value=100.0, step=0.5, format="%.2f")
    note = st.text_input("備註(選填)", placeholder="例如:突破前高、跌破支撐")
    if st.form_submit_button("新增提醒", type="primary"):
        code = mk.clean_code(code)
        if len(alerts) >= 30:
            st.error("最多 30 筆提醒")
        elif not mk.resolve_symbol(code):
            st.error(f"找不到代號「{code}」")
        else:
            try:
                db.add_alert(code, direction, price, note)
                st.rerun()
            except db.DBError as e:
                st.error(str(e))

# ---------------------------------------------------------------- 列表
st.markdown("##### 我的提醒")
if alerts.empty:
    st.caption("目前沒有提醒。")
    st.stop()

quotes = mk.get_quotes(tuple(sorted(set(alerts["symbol"]))))
for r in alerts.itertuples():
    q = quotes.get(r.symbol) or {}
    last = q.get("last")
    hit = last is not None and ((last >= r.price) if r.direction == ">=" else (last <= r.price))
    status = "✅ 已到價" if hit else ("⏳ 監控中" if last is not None else "— 尚無報價")
    cond = f"{'≥' if r.direction == '>=' else '≤'} {r.price:,.2f}"
    a, b, c = st.columns([5, 2, 1])
    a.markdown(f"**{r.symbol} {mk.stock_name(r.symbol)}**　{cond}" + (f"　<span style='color:#9ca3af'>{r.note}</span>" if r.note else ""),
               unsafe_allow_html=True)
    b.write(f"現價 {ui.num(last)}　{status}")
    if c.button("刪除", key=f"del_alert_{r.id}"):
        try:
            db.delete_alert(int(r.id))
            st.rerun()
        except db.DBError as e:
            st.error(str(e))
ui.disclaimer()
