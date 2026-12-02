import streamlit as st

import api
from components_project import project_item_controls


# Keep the theme identifiers stable so existing profile preferences remain valid.
THEMES = ["Cream", "Light", "Dark", "UT Knoxville"]

THEME_PALETTES = {
    "Cream": {
        "scheme": "light",
        "background": "#F5F0E8",
        "surface": "#E8DFD2",
        "sidebar": "#F5F0E8",
        "text": "#342D29",
        "muted": "#51443D",
        "border": "#D5C9B9",
        "accent": "#765546",
        "accent_text": "#FFFFFF",
        "link": "#765546",
        "secondary": "#87A96B",
    },
    "Dark": {
        "scheme": "dark",
        "background": "#0E1117",
        "surface": "#161B22",
        "sidebar": "#11161D",
        "text": "#F0F3F6",
        "muted": "#B4BFCC",
        "border": "#303A46",
        "accent": "#8BA4FF",
        "accent_text": "#101522",
        "link": "#B7C7FF",
        "secondary": "#6FAF91",
    },
    "Light": {
        "scheme": "light",
        "background": "#F4F6F9",
        "surface": "#FFFFFF",
        "sidebar": "#FFFFFF",
        "text": "#17212F",
        "muted": "#4D5B6B",
        "border": "#D6DEE8",
        "accent": "#315EA8",
        "accent_text": "#FFFFFF",
        "link": "#174B91",
        "secondary": "#7189AC",
    },
    "UT Knoxville": {
        "scheme": "light",
        "background": "#F5F3EF",
        "surface": "#FFFFFF",
        "sidebar": "#E6E6E6",
        "text": "#242424",
        "muted": "#555555",
        "border": "#D6D1CA",
        "accent": "#FF8200",
        "accent_text": "#1B1B1B",
        "link": "#984800",
        "secondary": "#666666",
    },
}

THEME_CSS = """
:root, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] {
    --background-color: var(--background) !important;
    --secondary-background-color: var(--surface) !important;
    --text-color: var(--text) !important;
    --primary-color: var(--accent) !important;
}
/* Reset Streamlit's configured colors everywhere before painting theme surfaces. */
*, *::before, *::after {
    background-color: transparent !important;
    color: var(--text) !important;
    border-color: var(--border) !important;
}
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
    background: var(--background) !important;
    color: var(--text) !important;
}
[data-testid="stHeader"], [data-testid="stToolbar"] { background-color: var(--background) !important; }
[data-testid="stSidebar"], [data-testid="stSidebarContent"] {
    background: var(--sidebar) !important;
    border-right: 1px solid var(--border);
    color: var(--text) !important;
}
[data-testid="stMetric"], [data-testid="stExpander"],
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stChatMessage"],
[data-testid="stAlert"], [data-testid="stTable"], [data-testid="stDataFrame"],
pre, code, table {
    background: var(--surface) !important;
    border-color: var(--border) !important;
}
[data-testid="stMetric"] { border: 1px solid var(--border) !important; padding: 14px; border-radius: 14px; }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 14px; }
[data-testid="stChatMessage"] { border: 1px solid var(--border) !important; border-radius: 16px; }
[data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {
    background: var(--surface) !important;
    color: var(--text) !important;
}
[data-baseweb="popover"] *, [data-baseweb="menu"] *, [role="listbox"] * { color: var(--text) !important; }
[role="option"]:hover { background: var(--background) !important; }
input:not([type="checkbox"]):not([type="radio"]), textarea, select,
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
    background-color: var(--surface) !important;
    color: var(--text) !important;
}
input::placeholder, textarea::placeholder { color: var(--muted) !important; opacity: 1; }
input[type="checkbox"], input[type="radio"] { accent-color: var(--accent) !important; }
option { background: var(--surface) !important; color: var(--text) !important; }
a, [data-testid="stMarkdownContainer"] a { color: var(--link) !important; }
.stApp h1, .stApp h2, .stApp h3, .stApp h4 { letter-spacing: -0.02em; }
.stApp p, .stApp li, .stApp label, [data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] *, [data-testid="stMetricLabel"] {
    color: var(--muted) !important;
}
.stButton > button, .stFormSubmitButton > button {
    color: var(--text) !important;
    background: var(--surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px;
}
.stButton > button:hover, .stFormSubmitButton > button:hover {
    border-color: var(--accent) !important;
    color: var(--text) !important;
}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
    background: var(--accent) !important;
    color: var(--accent_text) !important;
    border: 1px solid var(--accent) !important;
}
.stButton > button[kind="primary"] *, .stFormSubmitButton > button[kind="primary"] * {
    color: var(--accent_text) !important;
}
.stTabs [role="tab"][aria-selected="true"] { border-color: var(--accent) !important; }
.stButton > button:focus-visible, .stFormSubmitButton > button:focus-visible,
input:focus, textarea:focus { outline: 2px solid var(--accent) !important; outline-offset: 2px; }
[role="progressbar"] { background-color: var(--surface) !important; }
[role="progressbar"] > div { background-color: var(--secondary) !important; }
"""


def _ensure_theme():
    # Initialize valid saved and currently previewed theme values.
    if st.session_state.get("app_theme") not in THEMES:
        st.session_state.app_theme = "Cream"
    if st.session_state.get("saved_theme") not in THEMES:
        st.session_state.saved_theme = st.session_state.app_theme


def load_profile_theme():
    """Load a user's saved theme once after sign-in."""
    username = st.session_state.get("username")
    if not st.session_state.get("logged_in") or not username:
        return
    if st.session_state.get("theme_user") == username:
        return

    try:
        response = api.get_profile()
    except RuntimeError as exc:
        st.warning(f"Could not load your saved theme: {exc}")
    else:
        if response.ok:
            theme = response.json().get("theme")
            if theme in THEMES:
                st.session_state.app_theme = theme
                st.session_state.saved_theme = theme
                st.session_state.theme_selector = theme
        else:
            st.warning(f"Could not load your saved theme ({response.status_code}).")
    st.session_state.theme_user = username


def _preview_theme():
    # Apply the selected theme locally before it is persisted.
    st.session_state.app_theme = st.session_state.theme_selector


def _settings_popover_changed():
    # Restore the saved theme when the settings popover closes without saving.
    saved_theme = st.session_state.saved_theme
    st.session_state.theme_selector = saved_theme
    st.session_state.app_theme = saved_theme


def _start_theme_save():
    # Capture the selected theme and render the controls as disabled.
    st.session_state.theme_save_in_progress = True
    st.session_state.pending_theme = st.session_state.theme_selector
    st.rerun()


def _save_pending_theme():
    # Persist the captured theme and update the saved local baseline.
    selected_theme = st.session_state.pending_theme
    response = api.update_profile(theme=selected_theme)
    st.session_state.theme_save_in_progress = False
    st.session_state.pop("pending_theme", None)
    if not response.ok:
        st.error(f"Could not save your theme ({response.status_code}): {response.text}")
        return
    st.session_state.app_theme = selected_theme
    st.session_state.saved_theme = selected_theme
    st.success("Theme saved.")


def settings_menu():
    # Render theme controls and account actions in the settings popover.
    st.markdown(
        """
    <style>
        div[data-testid="stPopoverButton"] {
            position: fixed;
            top: 10px;
            right: 25px;
            z-index: 9999;
        }
    </style>
    """,
        unsafe_allow_html=True,
    )
    _ensure_theme()
    if st.session_state.get("theme_selector") not in THEMES:
        st.session_state.theme_selector = st.session_state.app_theme
    saving_theme = st.session_state.get("theme_save_in_progress", False)
    with st.popover("⚙️", key="settings_popover", on_change=_settings_popover_changed):
        st.selectbox(
            "Theme",
            THEMES,
            key="theme_selector",
            on_change=_preview_theme,
            disabled=saving_theme,
        )
        if st.session_state.theme_selector != st.session_state.saved_theme:
            st.button("Save theme", on_click=_start_theme_save, disabled=saving_theme)
        if st.button("Logout"):
            api.logout()
            st.rerun()
    if saving_theme:
        _save_pending_theme()


def apply_theme():
    # Inject the CSS for the current theme into the Streamlit page.
    _ensure_theme()
    palette = THEME_PALETTES[st.session_state.app_theme]
    variables = [
        f"color-scheme: {palette['scheme']};",
        f"--background-color: {palette['background']} !important;",
        f"--secondary-background-color: {palette['surface']} !important;",
        f"--text-color: {palette['text']} !important;",
        f"--primary-color: {palette['accent']} !important;",
    ]
    variables.extend(
        f"--{name}: {value};"
        for name, value in palette.items()
        if name != "scheme"
    )
    st.markdown(
        f"<style>:root {{ {' '.join(variables)} }}{THEME_CSS}</style>",
        unsafe_allow_html=True,
    )
    


def product_cards(products, per_row=3, key_prefix="browse", mode="browse", project_id=None, is_owner=False):
    """Show a list of product dicts as a grid of cards.
 
    key_prefix: must differ for each call on the same page (each button needs a unique key).
    mode: "browse"  -> "Add to project" menu + View button (Browse and Chatbot pages)
          "project" -> checklist buttons: I'll buy this / Mark bought / Release / Undo / Remove
                       (Projects page; pass project_id, and is_owner so owners get their extra buttons)
    """
    if not products:
        st.info("No products found. Try different words or loosen the filters.")
        return
 
    # Fetch the user's projects once for the whole grid, not once per card
    projects = []
    if mode == "browse":
        pr = api.get("/projects")
        projects = pr.json() if pr.ok else []
    # Shared projects show who they belong to, so two projects with the same name can be told apart
    project_names = {
        p["id"]: p["name"] if p.get("is_owner", True) else f"{p['name']} (shared by {p['owner']})"
        for p in projects
    }


    for start in range(0, len(products), per_row):
        row = products[start:start + per_row]
        cols = st.columns(per_row)  # always per_row columns so the last row stays aligned
        for col, p in zip(cols, row):
            with col.container(border=True):
                if p.get("image_url"):
                    st.image(p["image_url"])
                title = f"~~{p['title']}~~" if p.get("status") == "bought" else p["title"]  # crossed out once bought
                st.markdown(f"**{title}**")
                st.caption(f"{p.get('brand') or ''} · {p.get('category') or ''}")
                price = p.get("price")
                rating = p.get("rating")
                st.write(f"**${price:,.2f}**" if isinstance(price, (int, float)) else "**Price unavailable**")
                if rating is not None:
                    st.caption(f"⭐ {rating}/5")
                if p.get("recommendation_score") is not None:
                    st.progress(max(0, min(100, int(p["recommendation_score"]))) / 100)
                    st.caption(f"Personalized match: **{int(p['recommendation_score'])}/100**")
                if p.get("personalization_reasons"):
                    st.caption(" · ".join(p["personalization_reasons"]))
                if p.get("description"):
                    st.write(p["description"])
                if p.get("added_by"):  # only present inside shared projects
                    st.caption(f"Added by {p['added_by']}")
                if p.get("product_url"):
                    st.markdown(f"[View product ↗]({p['product_url']})")
 
                if mode == "project":
                    project_item_controls(p, project_id, is_owner, key_prefix)

                b1, b2 = st.columns(2)
                with b1:
                    if mode == "browse":
                        with st.popover("Add to project"):
                            if not projects:
                                st.caption("Create a project on the Projects page first.")
                            else:
                                pid = st.selectbox(
                                    "Project",
                                    [x["id"] for x in projects],
                                    format_func=lambda i: project_names[i],
                                    key=f"psel_{key_prefix}_{p['id']}",
                                )
                                if st.button("Add", key=f"padd_{key_prefix}_{p['id']}"):
                                    r = api.post(f"/projects/{pid}/items", product_id=p["id"])
                                    st.toast(r.json().get("message", "Added") if r.ok else "Couldn't add item")
                    elif mode == "project":
                        pass  # the buttons for this mode are drawn by project_item_controls above

def show_recovery_code(code, button_key):
    """Display the code until the user confirms they saved it. Returns True once dismissed."""
    st.warning("Save your recovery code now. It's the only way to reset your password if you forget it, "
               "and it won't be shown again.")
    st.code(code, language=None)
    if st.button("I've saved it", key=button_key):
        return True
    return False