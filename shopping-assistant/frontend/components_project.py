"""The checklist controls shown on each card inside a project: claim, mark bought, release, undo."""
import streamlit as st

import api


def show_flash():
    """Show (once) a message left by an action that failed, such as 'Jane#4821 is already buying this.'"""
    message = st.session_state.pop("flash", None)
    if message:
        st.warning(message)


def _detail(response):
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return detail if isinstance(detail, str) else "Something went wrong. Please try again."


def _act(method, path):
    """Send the change, then reload the page so everyone sees the real current state."""
    try:
        r = api.post(path) if method == "post" else api.delete(path)
    except RuntimeError as exc:
        st.session_state.flash = str(exc)
        st.rerun()
    if not r.ok:
        st.session_state.flash = _detail(r)  # for example: someone else claimed it a moment ago
    st.rerun()


def project_item_controls(p, project_id, is_owner, key_prefix):
    """Draw the status line and the right buttons for one item, depending on who is looking at it."""
    me = st.session_state.get("username", "")
    status = p.get("status", "available")
    claimed_by, bought_by = p.get("claimed_by"), p.get("purchased_by")
    item_url = f"/projects/{project_id}/items/{p['id']}"
    key = f"{key_prefix}_{p['id']}"
    b1, b2 = st.columns(2)

    if status == "bought":
        st.caption(f"✅ Bought by {'you' if bought_by == me else bought_by}")
        if bought_by == me or is_owner:
            if b1.button("Undo purchase", key=f"unbuy_{key}"):
                _act("delete", f"{item_url}/purchase")
    elif status == "claimed":
        if claimed_by == me:
            st.caption("🙋 You're buying this")
            if b1.button("Mark bought", key=f"buy_{key}", type="primary"):
                _act("post", f"{item_url}/purchase")
            if b2.button("Release", key=f"release_{key}"):
                _act("delete", f"{item_url}/claim")
        else:
            st.caption(f"🙋 {claimed_by} is buying this")
            if is_owner and b2.button("Release", key=f"release_{key}"):  # the owner can free it up
                _act("delete", f"{item_url}/claim")
    else:
        if b1.button("I'll buy this", key=f"claim_{key}", type="primary"):
            _act("post", f"{item_url}/claim")
        if b2.button("Remove", key=f"premove_{key}"):
            _act("delete", item_url)