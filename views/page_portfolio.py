import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import db, health, identity, ui
from core import market as mk

identity.require()
ui.page_title("持股管理", "記錄持股,看損益、配息與持股健康度")

try:
    hold = db.list_holdings()
except db.DBError as e:
    st.error(f"讀取持股失敗:{e}")
    st.caption("請確認已在 Supabase 執行 README 裡的 SQL,而且 Secrets 的網址與金鑰正確。")
    st.stop()

tab_over, tab_div, tab_edit = st.tabs(["損益與健康度", "配息統計", "新增 / 編輯"])

# ---------------------------------------------------------------- 損益與健康度
with tab_over:
    if hold.empty:
        st.info("還沒有持股,到「新增 / 編輯」分頁加入第一檔吧。")
    else:
        key = tuple(hold[["symbol", "shares", "cost"]].itertuples(index=False, name=None))
        if st.session_state.get("_ph_key") != key or st.button("重新計算", help="資料每 30 分鐘自動更新一次"):
            bar = st.progress(0, text="分析中…")
            st.session_state["_ph"] = health.portfolio_health(hold[["symbol", "shares", "cost"]], bar)
            st.session_state["_ph_key"] = key
            bar.empty()
        ph = st.session_state["_ph"]
        t = ph["table"]

        value, cost = t["value"].sum(), t["cost_total"].sum()
        pnl = value - cost
        label, color = ui.grade(ph["overall"])
        c = st.columns(4)
        c[0].metric("總市值", f"{value:,.0f}")
        c[1].metric("總成本", f"{cost:,.0f}")
        c[2].metric("未實現損益", f"{pnl:,.0f}", f"{pnl / cost * 100:+.2f}%" if cost else None, delta_color="inverse")
        c[3].metric("持股健康度", f"{ph['overall'] if ph['overall'] is not None else '—'} 分")
        st.markdown(f"整體評等:<b style='color:{color}'>{label}</b>"
                    f"　個股加權 {ph['weighted']} 分 · 分散度 {ph['diversification']} 分", unsafe_allow_html=True)

        if ph["warnings"]:
            st.markdown("<div class='card'><b>需要留意</b><br>" + "<br>".join("• " + w for w in ph["warnings"]) + "</div>", unsafe_allow_html=True)

        g1, g2, g3 = st.columns(3)
        with g1:
            fig = go.Figure(go.Pie(labels=t["name"], values=t["value"], hole=.55, textinfo="label+percent"))
            fig.update_layout(title="個股比重", showlegend=False)
            st.plotly_chart(ui.style_fig(fig, 320), use_container_width=True)
        with g2:
            ind = t.groupby("industry")["value"].sum().reset_index()
            fig = go.Figure(go.Pie(labels=ind["industry"], values=ind["value"], hole=.55, textinfo="label+percent"))
            fig.update_layout(title="產業比重", showlegend=False)
            st.plotly_chart(ui.style_fig(fig, 320), use_container_width=True)
        with g3:
            s = t.dropna(subset=["health"]).sort_values("health")
            fig = go.Figure(go.Bar(x=s["health"], y=s["name"], orientation="h",
                                   marker_color=[ui.grade(v)[1] for v in s["health"]], text=s["health"], textposition="outside"))
            fig.update_layout(title="各檔健康度", xaxis=dict(range=[0, 105]))
            st.plotly_chart(ui.style_fig(fig, 320), use_container_width=True)

        st.markdown("##### 個股明細")
        show = t[["symbol", "name", "industry", "shares", "cost", "price", "value", "weight", "pnl_pct", "health", "tech", "chip", "fund"]].rename(columns={
            "symbol": "代號", "name": "名稱", "industry": "產業", "shares": "股數", "cost": "成本", "price": "現價",
            "value": "市值", "weight": "比重%", "pnl_pct": "損益%", "health": "健康度", "tech": "技術", "chip": "籌碼", "fund": "基本"})
        st.dataframe(show, hide_index=True, use_container_width=True, column_config={
            "股數": st.column_config.NumberColumn(format="%,.0f"),
            "成本": st.column_config.NumberColumn(format="%.2f"),
            "現價": st.column_config.NumberColumn(format="%.2f"),
            "市值": st.column_config.NumberColumn(format="%,.0f"),
            "比重%": st.column_config.NumberColumn(format="%.1f"),
            "損益%": st.column_config.NumberColumn(format="%+.1f"),
        })

        with st.expander("查看每一檔的評分依據"):
            tone = {"bull": "偏多", "bear": "偏空", "neutral": "中性"}
            for r in t.itertuples():
                d = r.detail
                st.markdown(f"**{r.symbol} {r.name}**(健康度 {r.health if r.health is not None else '—'})")
                if d.get("spread", 0) >= 40:
                    st.caption(f"⚠️ 三面分數差距 {d['spread']} 分,訊號分歧")
                st.markdown("技術:" + "；".join(f"{tone[a]}-{b}" for a, b in d["tech_notes"][:6]))
                st.markdown("籌碼:" + "；".join(d["chip_notes"]))
                st.markdown("基本:" + "；".join(d["fund_notes"]))
                st.divider()
        with st.expander("健康度怎麼算?"):
            st.markdown(
                "- **個股健康度** = 技術面 40% + 籌碼面 30% + 基本面 30%(缺資料的面向會自動重新配權)\n"
                "- **技術面**:股價與 20/60 日線、均線排列、MACD、KD、RSI、近期漲跌與量能\n"
                "- **籌碼面**:近 5 日(占 60%)與近 20 日(占 40%)三大法人買賣超**占成交量的比例**,"
                "近 5 日 ±10%、近 20 日 ±20% 以上為滿分或 0 分,中間線性給分\n"
                "- **基本面**:本益比、淨利率、ROE、營收年增、負債權益比,各項線性給分(沒有斷崖)\n"
                "- **整體健康度** = 個股市值加權 70% + 分散度 30%(單一持股集中度、檔數、產業數)\n"
                "- 80+ 優良、65+ 良好、50+ 普通、50 以下需留意。這是量化參考,不是買賣訊號。")
        ui.disclaimer()

# ---------------------------------------------------------------- 配息統計
with tab_div:
    if hold.empty:
        st.info("還沒有持股。")
    else:
        today = ui.today_tw()
        rows, upcoming = [], []
        for h in hold.itertuples():
            ev = mk.get_dividend_events(h.symbol)
            name = mk.stock_name(h.symbol)
            ttm = 0.0
            if not ev.empty:
                ex = ev[ev["kind"] == "除息"]
                ttm = float(ex[(ex["date"] > today - dt.timedelta(days=365)) & (ex["date"] <= today)]["cash"].sum())
                fut = ev[(ev["date"] >= today) & (ev["kind"].isin(["除息", "現金股利發放"])) & (ev["cash"] > 0)]
                for f in fut.itertuples():
                    upcoming.append({"日期": f.date, "倒數": f"{(f.date - today).days} 天後", "代號": h.symbol, "名稱": name,
                                     "類型": f.kind, "每股": f.cash, "預估金額": f.cash * h.shares})
            hist = mk.get_history(h.symbol, "5d")
            price = float(hist["Close"].iloc[-1]) if not hist.empty else None
            rows.append({"代號": h.symbol, "名稱": name, "股數": h.shares, "近12個月每股現金股利": ttm,
                         "預估年配息": ttm * h.shares,
                         "成本殖利率%": ttm / h.cost * 100 if h.cost else None,
                         "現價殖利率%": ttm / price * 100 if price else None})
        df = pd.DataFrame(rows)
        total = df["預估年配息"].sum()
        cost_total = float((hold["shares"] * hold["cost"]).sum())
        c = st.columns(3)
        c[0].metric("預估年配息(近 12 個月推算)", f"{total:,.0f} 元")
        c[1].metric("相對成本的殖利率", f"{total / cost_total * 100:.2f}%" if cost_total else "—")
        c[2].metric("未來已公告配息", f"{sum(u['預估金額'] for u in upcoming):,.0f} 元")

        if total > 0:
            s = df[df["預估年配息"] > 0].sort_values("預估年配息")
            fig = go.Figure(go.Bar(x=s["預估年配息"], y=s["名稱"], orientation="h", marker_color="#93c5fd",
                                   hovertemplate="%{x:,.0f} 元"))
            fig.update_layout(title="各檔預估年配息(元)")
            st.plotly_chart(ui.style_fig(fig, 300), use_container_width=True)

        st.dataframe(df, hide_index=True, use_container_width=True, column_config={
            "股數": st.column_config.NumberColumn(format="%,.0f"),
            "近12個月每股現金股利": st.column_config.NumberColumn(format="%.2f"),
            "預估年配息": st.column_config.NumberColumn(format="%,.0f"),
            "成本殖利率%": st.column_config.NumberColumn(format="%.2f"),
            "現價殖利率%": st.column_config.NumberColumn(format="%.2f"),
        })
        st.markdown("##### 即將到來")
        if upcoming:
            up = pd.DataFrame(upcoming).sort_values("日期")
            st.dataframe(up, hide_index=True, use_container_width=True, column_config={
                "每股": st.column_config.NumberColumn(format="%.2f"),
                "預估金額": st.column_config.NumberColumn(format="%,.0f"),
            })
        else:
            st.caption("目前沒有已公告、尚未到來的現金配息。")
        st.caption("預估年配息 = 近 12 個月已除息的每股現金股利 × 持有股數,**不代表未來會配一樣的金額**;"
                   "未扣除所得稅與二代健保補充保費,實際入帳金額以券商與公司公告為準。")

# ---------------------------------------------------------------- 新增 / 編輯
with tab_edit:
    st.markdown("##### 新增持股")
    with st.form("add_hold", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        code = c1.text_input("股票代號", placeholder="2330")
        shares = c2.number_input("股數(股)", min_value=1, value=1000, step=100)
        cost = c3.number_input("每股平均成本", min_value=0.0, value=0.0, step=0.5, format="%.2f")
        note = st.text_input("備註(選填)")
        if st.form_submit_button("新增", type="primary"):
            code = mk.clean_code(code)
            if not mk.resolve_symbol(code):
                st.error(f"找不到代號「{code}」")
            elif cost <= 0:
                st.error("請輸入成本")
            else:
                try:
                    db.add_holding(code, shares, cost, note)
                    st.rerun()
                except db.DBError as e:
                    st.error(str(e))
    st.caption("股數單位為「股」(1 張 = 1,000 股),成本為每股平均成本。")

    if not hold.empty:
        st.markdown("##### 修改 / 刪除")
        labels = {int(r.id): f"{r.symbol} {mk.stock_name(r.symbol)}" for r in hold.itertuples()}
        hid = st.selectbox("選擇持股", list(labels), format_func=labels.get)
        r = hold[hold["id"] == hid].iloc[0]
        with st.form("edit_hold"):
            c1, c2 = st.columns(2)
            ns = c1.number_input("股數(股)", min_value=1, value=int(r.shares), step=100)
            nc = c2.number_input("每股平均成本", min_value=0.01, value=float(r.cost), step=0.5, format="%.2f")
            nn = st.text_input("備註", value=r.note or "")
            b1, b2 = st.columns(2)
            try:
                if b1.form_submit_button("儲存修改", type="primary"):
                    db.update_holding(int(hid), ns, nc, nn)
                    st.rerun()
                if b2.form_submit_button("刪除這檔"):
                    db.delete_holding(int(hid))
                    st.rerun()
            except db.DBError as e:
                st.error(str(e))
