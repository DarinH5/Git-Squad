"""The checklist controls shown on each card inside a project: claim, mark bought, release, undo."""
import streamlit as st

import api


def show_flash():
    """Show (once) a message left by an action that failed, such as 'Jane#4821 is already buying this.'"""
    message = st.session_state.pop("flash", None)
    if message:
        st.warning(message)


# The note button gets an accent outline so it reads as clickable, and fills in on hover
# (the same treatment as the Google button on the sign-in page).
NOTE_BUTTON_CSS = """
<style>
.stApp [class*="st-key-notebtn_"] button {
    border: 2px solid var(--accent, #747775) !important;
    background: var(--surface, #ffffff) !important;
    color: var(--text, #1f1f1f) !important;
    font-weight: 600;
}
.stApp [class*="st-key-notebtn_"] button * { color: inherit !important; }
.stApp [class*="st-key-notebtn_"] button:hover {
    background: var(--accent, #f2f2f2) !important;
    color: var(--accent_text, #1f1f1f) !important;
}
</style>
"""

# The Still needed / Claimed / Bought filter options light up under the cursor
FILTER_HOVER_CSS = """
<style>
.stApp [class*="st-key-filter_"] label {
    padding: 0.3rem 0.7rem; border: 1px solid transparent !important; border-radius: 8px;
    cursor: pointer; transition: background-color 0.12s;
}
.stApp [class*="st-key-filter_"] label:hover {
    background: var(--accent, #f2f2f2) !important; border-color: var(--accent, #747775) !important;
}
.stApp [class*="st-key-filter_"] label:hover * { color: var(--accent_text, #1f1f1f) !important; }
</style>
"""


def _detail(response):
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return detail if isinstance(detail, str) else "Something went wrong. Please try again."


def _act(method, path, body=None):
    """Send the change, then reload the page so everyone sees the real current state."""
    try:
        r = api.post(path, body=body) if method == "post" else api.delete(path)
    except RuntimeError as exc:
        st.session_state.flash = str(exc)
        st.rerun()
    if not r.ok:
        st.session_state.flash = _detail(r)  # for example: someone else claimed it a moment ago
    st.rerun()


def _note_controls(p, item_url, key):
    """A short preview of the note, plus a popover where any member can write or edit it."""
    note = (p.get("note") or "").strip()
    if note:
        preview = note if len(note) <= 90 else note[:90].rstrip() + "…"
        st.caption(f":material/sticky_note_2: {preview}")
    try:
        holder = st.container(key=f"notebtn_{key}")  # gives the CSS above something to target
    except TypeError:  # a Streamlit too old for keyed containers: the button just keeps the default look
        holder = st.container()
    with holder, st.popover("Edit note" if note else "Add note",
                            icon=":material/edit_note:" if note else ":material/note_add:",
                            use_container_width=True):
        text = st.text_area("Note", value=note, max_chars=500, height=120, key=f"note_text_{key}",
                            placeholder="Size, colour, a better price somewhere else…")
        if p.get("note_by") and note:
            st.caption(f"Last edited by {p['note_by']}")
        s1, s2 = st.columns(2)
        if s1.button("Save note", key=f"note_save_{key}", type="primary"):
            _act("post", f"{item_url}/note", body={"note": text.strip()})
        if note and s2.button("Clear", key=f"note_clear_{key}"):
            _act("post", f"{item_url}/note", body={"note": ""})


def project_item_controls(p, project_id, is_owner, key_prefix):
    """Draw the status line and the right buttons for one item, depending on who is looking at it."""
    me = st.session_state.get("username", "")
    status = p.get("status", "available")
    claimed_by, bought_by = p.get("claimed_by"), p.get("purchased_by")
    item_url = f"/projects/{project_id}/items/{p['id']}"
    key = f"{key_prefix}_{p['id']}"
    b1, b2 = st.columns(2)

    if status == "bought":
        st.caption(f"Bought by {'you' if bought_by == me else bought_by}")
        if bought_by == me or is_owner:
            if b1.button("Undo purchase", key=f"unbuy_{key}"):
                _act("delete", f"{item_url}/purchase")
    elif status == "claimed":
        if claimed_by == me:
            st.caption("You're buying this")
            if b1.button("Mark bought", key=f"buy_{key}", type="primary"):
                _act("post", f"{item_url}/purchase")
            if b2.button("Release", key=f"release_{key}"):
                _act("delete", f"{item_url}/claim")
        else:
            st.caption(f"{claimed_by} is buying this")
            if is_owner and b2.button("Release", key=f"release_{key}"):  # the owner can free it up
                _act("delete", f"{item_url}/claim")
    else:
        if b1.button("I'll buy this", key=f"claim_{key}", type="primary"):
            _act("post", f"{item_url}/claim")
        if b2.button("Remove", key=f"premove_{key}"):
            _act("delete", item_url)

    _note_controls(p, item_url, key)
