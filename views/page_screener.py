import streamlit as st

from core import db, identity, ui
from core import market as mk
from core import screener as sc

ui.page_title("選股篩選", "用技術條件從一份清單裡找出值得再看一眼的股票(僅供參考,不是買賣建議)")

# ---------------------------------------------------------------- 1. 選清單
src = st.radio("要篩選哪一份清單?", ["範例大型股", "我的持股 + 自選", "自己輸入"], horizontal=True)
if src == "範例大型股":
    codes = list(sc.SAMPLE_UNIVERSE)
    st.caption("這是一份常見大型股的**範例清單**,不是任何指數的正式成分股,也可能過時。想精準篩選請選「自己輸入」。")
elif src == "我的持股 + 自選":
    if not identity.current():
        st.info("👤 請先在左側「我的資料」輸入名稱,才能使用你的持股與自選股。")
        st.stop()
    codes = db.my_symbols()
    if not codes:
        st.info("你還沒有持股或自選股,先到「持股管理」或「自選看板」加入。")
        st.stop()
else:
    txt = st.text_area("輸入股票代號(逗號或換行分隔,最多 60 檔)", value="2330, 2454, 2317", height=90)
    codes = [mk.clean_code(c) for c in txt.replace("、", ",").replace("\n", ",").split(",") if c.strip()]
codes = list(dict.fromkeys(codes))[: sc.MAX_UNIVERSE]
st.write(f"清單共 **{len(codes)}** 檔")

# ---------------------------------------------------------------- 2. 條件
with st.expander("篩選條件", expanded=True):
    a, b = st.columns(2)
    picked = []
    for i, (k, desc) in enumerate(sc.BOOL_CONDS.items()):
        if (a if i % 2 == 0 else b).checkbox(f"{k}", help=desc, key=f"sc_{k}"):
            picked.append(k)
    c1, c2, c3, c4 = st.columns(4)
    rsi = c1.slider("RSI 範圍", 0, 100, (0, 100))
    vol_min = c2.slider("量比至少(今日量 ÷ 20 日均量)", 0.0, 5.0, 0.0, 0.1)
    ret20 = c3.slider("近 20 日漲幅 %", -50, 100, (-50, 100))
    score_min = c4.slider("技術分數至少", 0, 100, 0, 5)

# ---------------------------------------------------------------- 3. 掃描
if st.button("開始掃描", type="primary", disabled=not codes):
    with st.spinner(f"下載 {len(codes)} 檔日線並計算指標…"):
        data = mk.get_batch_history(tuple(codes), "9mo")
        names = {c: mk.stock_name(c) for c in data}
        st.session_state["screen_df"] = sc.scan(data, names)
        st.session_state["screen_missing"] = [c for c in codes if c not in data]

df = st.session_state.get("screen_df")
if df is None:
    st.caption("設定好條件後按「開始掃描」。掃描結果會保留,之後調整條件不需要重掃。")
    ui.disclaimer()
    st.stop()

if df.empty:
    st.warning("沒有任何一檔取得足夠的日線資料(至少需要約 65 個交易日)。")
    st.stop()

res = sc.apply_filters(df, picked, rsi, vol_min, ret20, score_min)
st.markdown(f"##### 符合條件:{len(res)} / {len(df)} 檔")
if res.empty:
    st.info("沒有符合的股票,放寬條件試試。")
else:
    show = res[["代號", "名稱", "收盤", "漲跌幅%", "量比", "RSI", "近20日漲幅%", "MA20乖離%", "技術分數"]]
    st.dataframe(
        show, hide_index=True, use_container_width=True,
        column_config={
            "收盤": st.column_config.NumberColumn(format="%.2f"),
            "漲跌幅%": st.column_config.NumberColumn(format="%+.2f"),
            "量比": st.column_config.NumberColumn(format="%.2f"),
            "RSI": st.column_config.NumberColumn(format="%.0f"),
            "近20日漲幅%": st.column_config.NumberColumn(format="%+.1f"),
            "MA20乖離%": st.column_config.NumberColumn(format="%+.1f"),
            "技術分數": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
        },
    )
missing = st.session_state.get("screen_missing") or []
if missing:
    st.caption("以下代號抓不到足夠資料,已略過:" + "、".join(missing))
st.caption("只看價量技術條件;日線資料來自 Yahoo,盤中約延遲 15–20 分鐘。")
ui.disclaimer()
