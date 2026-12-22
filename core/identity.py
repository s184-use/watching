"""「使用者名稱」身分:不用註冊、不用密碼,輸入名稱(+選填保護碼)就能存取自己的資料。

資料庫裡存的不是名稱,而是 SHA-256 雜湊後的金鑰:
    金鑰 = SHA256( 鹽 | 名稱(正規化) | 保護碼 )
- 沒設保護碼:任何人只要輸入相同名稱,就會看到同一份資料(像共用暱稱,適合信任的親友)。
- 有設保護碼:名稱+保護碼都對才是同一份資料;保護碼一換就等於換成另一份新資料,忘記也找不回。
"""
import hashlib
import unicodedata

import streamlit as st

from core.config import secret


def _norm(name: str) -> str:
    return unicodedata.normalize("NFKC", name or "").strip().lower()


def make_key(name: str, pin: str = "") -> str:
    salt = secret("OWNER_SALT", "stockapp-v2")
    raw = f"{salt}|{_norm(name)}|{pin or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def valid_name(name: str) -> str | None:
    """合法回傳 None,否則回傳錯誤訊息。"""
    n = (name or "").strip()
    if len(n) < 2:
        return "名稱至少 2 個字"
    if len(n) > 30:
        return "名稱最多 30 個字"
    return None


def current() -> dict | None:
    return st.session_state.get("me")


def owner() -> str:
    me = current()
    return me["key"] if me else ""


def enter(name: str, pin: str = "", set_url: bool = True) -> str | None:
    err = valid_name(name)
    if err:
        return err
    name = name.strip()
    st.session_state["me"] = {"name": name, "key": make_key(name, pin), "pin": bool(pin)}
    for k in ("my_symbols",):
        st.session_state.pop(k, None)
    if set_url:
        try:
            st.query_params["u"] = name
            if pin:
                st.query_params["p"] = "1"
            elif "p" in st.query_params:
                del st.query_params["p"]
        except Exception:
            pass
    return None


def leave() -> None:
    for k in ("me", "my_symbols"):
        st.session_state.pop(k, None)
    try:
        for k in ("u", "p"):
            if k in st.query_params:
                del st.query_params[k]
    except Exception:
        pass


def restore_from_url() -> None:
    """重新整理網頁時,沒有保護碼的名稱可以自動恢復;有保護碼的要重新輸入。"""
    if current():
        return
    try:
        u = st.query_params.get("u")
        p = st.query_params.get("p")
    except Exception:
        return
    if not u:
        return
    if p == "1":
        st.session_state["_prefill_name"] = u
    else:
        enter(u, "", set_url=False)


def sidebar() -> None:
    me = current()
    with st.sidebar.expander("我的資料(持股 / 自選)", expanded=me is None):
        if me:
            st.write(f"目前使用:**{me['name']}**" + ("(有保護碼)" if me["pin"] else ""))
            if st.button("切換 / 登出", key="id_leave"):
                leave()
                st.rerun()
            return
        name = st.text_input("你的名稱", key="id_name", value=st.session_state.get("_prefill_name", ""),
                             placeholder="例如:小明")
        pin = st.text_input("保護碼(選填)", key="id_pin", type="password")
        if st.button("進入", type="primary", key="id_enter"):
            err = enter(name, pin)
            if err:
                st.error(err)
            else:
                st.rerun()
        st.caption(
            "不用註冊。**沒有設保護碼時,任何人輸入相同名稱都看得到你的資料**,請取不容易重複的名稱。"
            "設了保護碼就只有名稱+保護碼都對的人看得到;保護碼忘記無法找回,更換保護碼等於換成另一份新資料。"
        )


def require() -> dict:
    """需要名稱的頁面開頭呼叫:沒輸入名稱就提示並停止。"""
    me = current()
    if me:
        return me
    st.info("請先在左側「我的資料」輸入你的名稱(不用註冊),就能使用這個功能。")
    st.stop()
