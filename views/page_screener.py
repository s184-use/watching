import streamlit as st

from core import db, identity, ui
from core import market as mk
from core import screener as sc

ui.page_title("選股篩選", "用技術條件從清單裡找出值得再看一眼的股票(僅供參考,不是買賣建議)")

# ---------------------------------------------------------------- 1. 選清單
imap = mk.industry_map()
sources = ["範例清單(約 130 檔)"] + (["依市場與產業挑選"] if imap else []) + ["我的持股 + 自選", "自己輸入"]
src = st.radio("要篩選哪一份清單?", sources, horizontal=True)
if src.startswith("範例清單"):
    groups = st.multiselect("要包含哪些類型", list(sc.SAMPLE_GROUPS), default=list(sc.SAMPLE_GROUPS))
    codes = [c for g in groups for c in sc.SAMPLE_GROUPS[g]]
    st.caption("這是一份常見股票與 ETF 的**範例清單**,不是任何指數的正式成分股,也可能過時。想精準篩選請用「依市場與產業挑選」或「自己輸入」。")
elif src == "依市場與產業挑選":
    mkts = st.multiselect("市場", ["上市", "上櫃"], default=["上市"])
    inds = sorted({i for (m, i) in imap if m in mkts})
    picked_inds = st.multiselect("產業(可多選)", inds, placeholder="先選一到數個產業,例如:半導體業")
    codes = [c for (m, i), cs in imap.items() if m in mkts and i in picked_inds for c in cs]
    if picked_inds:
        st.caption(f"所選產業共 {len(codes)} 檔;一次最多掃描 {sc.MAX_UNIVERSE} 檔,超過的會被截斷。")
elif src == "我的持股 + 自選":
    if not identity.current():
        st.info("請先在左側「我的資料」輸入名稱,才能使用你的持股與自選股。")
        st.stop()
    codes = db.my_symbols()
    if not codes:
        st.info("你還沒有持股或自選股,先到「持股管理」或「自選看板」加入。")
        st.stop()
else:
    txt = st.text_area(f"輸入股票代號(逗號或換行分隔,最多 {sc.MAX_UNIVERSE} 檔)", value="2330, 2454, 2317", height=90)
    codes = [mk.clean_code(c) for c in txt.replace("、", ",").replace("\n", ",").split(",") if c.strip()]
codes = list(dict.fromkeys(codes))[: sc.MAX_UNIVERSE]
st.write(f"清單共 **{len(codes)}** 檔")
if len(codes) > 80:
    st.caption(f"檔數多時要分批下載,預估需要 {max(1, len(codes) // 40)} 分鐘左右(第一次最慢,之後 10 分鐘內相同清單會很快)。")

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
    chunks = [codes[i:i + sc.CHUNK] for i in range(0, len(codes), sc.CHUNK)]
    data: dict = {}
    bar = st.progress(0.0, text=f"下載 {len(codes)} 檔日線…")
    for i, ch in enumerate(chunks):
        data.update(mk.get_batch_history(tuple(ch), "9mo"))
        bar.progress((i + 1) / len(chunks), text=f"已處理 {min((i + 1) * sc.CHUNK, len(codes))} / {len(codes)} 檔")
    bar.progress(1.0, text="計算指標…")
    names = {c: mk.stock_name(c) for c in data}
    st.session_state["screen_df"] = sc.scan(data, names)
    st.session_state["screen_missing"] = [c for c in codes if c not in data]
    bar.empty()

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
    st.caption("以下代號抓不到足夠資料,已略過:" + "、".join(missing[:30]) + (f" …等 {len(missing)} 檔" if len(missing) > 30 else ""))
st.caption("只看價量技術條件;日線資料來自 Yahoo,盤中約延遲 15–20 分鐘。")
ui.disclaimer()
