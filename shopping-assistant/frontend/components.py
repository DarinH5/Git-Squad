from pathlib import Path

import streamlit as st

import api
from components_project import project_item_controls


# Keep the theme identifiers stable so existing profile preferences remain valid.
THEMES = ["Cream", "Light", "Dark", "UT Knoxville", "Christmas", "Persona 5", "Synthwave"]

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
    # Dark pine green with holly red and gold
    "Christmas": {
        "scheme": "dark",
        "background": "#0F2A1D",
        "surface": "#17382A",
        "sidebar": "#0B2015",
        "text": "#F6EFE6",
        "muted": "#C9D6CB",
        "border": "#2F5A43",
        "accent": "#D42A35",
        "accent_text": "#FFFFFF",
        "link": "#FFD479",
        "secondary": "#F2C14E",
    },
    # Black, red and white
    "Persona 5": {
        "scheme": "dark",
        "background": "#0B0B0B",
        "surface": "#171717",
        "sidebar": "#000000",
        "text": "#FFFFFF",
        "muted": "#CFCFCF",
        "border": "#3A3A3A",
        "accent": "#E60012",
        "accent_text": "#FFFFFF",
        "link": "#FF5A66",
        "secondary": "#FFFFFF",
    },
    # Deep purple with neon pink and cyan
    "Synthwave": {
        "scheme": "dark",
        "background": "#1A1033",
        "surface": "#2A1B4D",
        "sidebar": "#140B29",
        "text": "#F8E9FF",
        "muted": "#CDBBEA",
        "border": "#4B2F85",
        "accent": "#FF2E97",
        "accent_text": "#1A1033",
        "link": "#5EEAFF",
        "secondary": "#5EEAFF",
    },
}

# Extra styling for the themed ones. Keep blank lines out: a blank line would end the <style> block in markdown.
THEME_EXTRA_CSS = {
    "Christmas": """
.stApp::before { content: ""; position: fixed; top: 0; left: 0; right: 0; height: 6px; z-index: 1000001;
    background: repeating-linear-gradient(45deg, #D42A35 0 12px, #F6EFE6 12px 24px); }
[data-testid="stMain"] { background-image: radial-gradient(rgba(255, 255, 255, 0.16) 1.5px, transparent 1.5px) !important; background-size: 38px 38px !important; }
[data-testid="stSidebar"] { border-right: 2px solid #F2C14E !important; }
.stApp h1, .stApp h1 * { color: #F2C14E !important; }
""",
    "Persona 5": """
[data-testid="stMain"] { background-image: linear-gradient(135deg, transparent 0 80%, rgba(230, 0, 18, 0.22) 80% 100%) !important; }
[data-testid="stSidebar"] { border-right: 4px solid #E60012 !important; }
.stApp h1, .stApp h2, .stApp h3 { text-transform: uppercase; font-style: italic; font-weight: 900 !important; letter-spacing: 0.02em; }
.stApp h1 { text-shadow: 3px 3px 0 #E60012; }
.stApp button, .stApp input, .stApp textarea, .stApp [data-baseweb="select"] > div, .stApp [data-testid="stChatMessage"],
.stApp [data-testid="stVerticalBlockBorderWrapper"], .stApp [class*="st-key-productcard_"], .stApp [data-testid="stExpander"],
.stApp [data-testid="stAlert"] { border-radius: 0 !important; }
.stApp [class*="st-key-productcard_"] { border: 2px solid #E60012 !important; }
""",
    "Synthwave": """
[data-testid="stMain"] { background-image: linear-gradient(180deg, transparent 65%, rgba(255, 46, 151, 0.14) 100%) !important; }
[data-testid="stSidebar"] { border-right: 1px solid #FF2E97 !important; box-shadow: 0 0 18px rgba(255, 46, 151, 0.25); }
.stApp h1, .stApp h1 * { color: #FF2E97 !important; }
.stApp h1 { text-shadow: 0 0 14px rgba(255, 46, 151, 0.7); }
.stApp button:hover { box-shadow: 0 0 14px rgba(255, 46, 151, 0.6); }
""",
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
/* Inside an assistant reply the product cards and the "how it worked" box use the page colour,
   so they stand out from the reply bubble instead of blending into it */
[data-testid="stChatMessage"] [data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stChatMessage"] [class*="st-key-productcard_"],
[data-testid="stChatMessage"] [data-testid="stExpander"] {
    background: var(--background) !important;
    border-color: var(--border) !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12);
}
[data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {
    background: var(--surface) !important;
    color: var(--text) !important;
}
[data-testid="stPopoverBody"], [data-baseweb="popover"] > div { background: var(--surface) !important; }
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
.stButton > button, .stFormSubmitButton > button, .stLinkButton a, .stDownloadButton > button,
[data-testid="stPopoverButton"] { transition: background-color 0.12s, border-color 0.12s, color 0.12s, opacity 0.12s; }
/* Hover: plain buttons fill with the accent colour, filled (primary) buttons soften a little */
.stButton > button:not([kind^="primary"]):not(:disabled):hover,
.stFormSubmitButton > button:not([kind^="primary"]):not(:disabled):hover,
.stDownloadButton > button:not(:disabled):hover, .stLinkButton a:hover,
[data-testid="stPopoverButton"]:not(:disabled):hover {
    background: var(--accent) !important;
    border-color: var(--accent) !important;
    color: var(--accent_text) !important;
}
.stButton > button:not([kind^="primary"]):not(:disabled):hover *,
.stFormSubmitButton > button:not([kind^="primary"]):not(:disabled):hover *,
.stDownloadButton > button:not(:disabled):hover *, .stLinkButton a:hover *,
[data-testid="stPopoverButton"]:not(:disabled):hover * { color: var(--accent_text) !important; }
.stButton > button[kind^="primary"]:not(:disabled):hover,
.stFormSubmitButton > button[kind^="primary"]:not(:disabled):hover { opacity: 0.85; }
.stButton > button[kind^="primary"], .stFormSubmitButton > button[kind^="primary"] {
    background: var(--accent) !important;
    color: var(--accent_text) !important;
    border: 1px solid var(--accent) !important;
}
.stButton > button[kind^="primary"] *, .stFormSubmitButton > button[kind^="primary"] * {
    color: var(--accent_text) !important;
}
/* Progress bars: the reset above makes Streamlit's track and fill transparent, so paint them again */
[data-testid="stProgressBarTrack"] { background-color: var(--border) !important; border-radius: 999px; }
[data-testid="stProgressBarTrack"] > div { background-color: var(--accent) !important; border-radius: 999px; }
.stTabs [role="tab"][aria-selected="true"] { border-color: var(--accent) !important; }
.stButton > button:focus-visible, .stFormSubmitButton > button:focus-visible,
input:focus, textarea:focus { outline: 2px solid var(--accent) !important; outline-offset: 2px; }
"""


FACES_DIR = Path(__file__).resolve().parent / "assets" / "faces"
_MASCOT_CSS = """<style>
[class*="st-key-mascot_"] img { image-rendering: pixelated; }
</style>"""


AVATAR_CSS = """<style>
[data-testid="stChatMessageAvatarImage"], [data-testid="stChatMessageAvatarAssistant"] img {
    width: 2.9rem !important; height: 2.9rem !important; border-radius: 0 !important;
    object-fit: contain; image-rendering: pixelated; background: transparent !important;
}
</style>"""


def face_path(face):
    """Path of a mascot face image, or None if the file is missing (the app then just skips the picture)."""
    path = FACES_DIR / f"{face}.png"
    return str(path) if path.exists() else None


def mascot_message(face, text, kind="info"):
    """A mascot face on the left with the message beside it. kind is info, error, warning or success."""
    show = getattr(st, kind)
    path = face_path(face)
    if not path:
        show(text)
        return
    st.markdown(_MASCOT_CSS, unsafe_allow_html=True)
    left, right = st.columns([1, 6], vertical_alignment="center")
    try:
        holder = left.container(key=f"mascot_{face}_{abs(hash(text)) % 100000}")  # lets the CSS keep the pixels sharp
    except TypeError:
        holder = left.container()
    holder.image(path, use_container_width=True)
    with right:
        show(text)


def mascot_error(text):
    """Something failed: the distraught face with the error message."""
    mascot_message("distraught", text, "error")


def mascot_empty(text):
    """Nothing found or nothing saved yet: the judging face with the message."""
    mascot_message("judging", text, "info")


def invite_badge(count):
    """A small count pill on the Collections link in the sidebar, shown while invitations are waiting."""
    if count <= 0:
        return
    st.markdown(
        """<style>
        [data-testid="stSidebarNav"] a[href$="projects_page"]::after {
            content: "%s"; margin-left: auto; min-width: 1.25rem; height: 1.25rem; padding: 0 0.35rem;
            border-radius: 999px; background: var(--accent, #444) !important; color: var(--accent_text, #fff) !important;
            font-size: 0.72rem; font-weight: 600; line-height: 1.25rem; text-align: center; box-sizing: border-box;
        }
        </style>""" % (str(count) if count < 10 else "9+"),
        unsafe_allow_html=True,
    )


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


def _select_theme(widget_key):
    """The profile dropdown changed: show the new theme at once, then save it to the profile.

    If the server refuses (for example it doesn't allow that theme name), go back to the previous theme
    and leave a message for theme_picker() to show.
    """
    choice = st.session_state[widget_key]
    previous = st.session_state.get("saved_theme", "Cream")
    st.session_state.app_theme = choice  # the page repaints with this on the rerun that follows
    try:
        response = api.update_profile(theme=choice)
        ok, status = response.ok, response.status_code
    except RuntimeError as exc:
        ok, status = False, str(exc)
    if ok:
        st.session_state.saved_theme = choice
        st.session_state.theme_selector = choice  # keep the gear menu's dropdown in step
        st.session_state.theme_message = ("success", f"{choice} theme saved.")
    else:
        st.session_state.app_theme = previous
        st.session_state.theme_selector = previous
        hint = (" The server may not allow that theme name; check ProfileUpdate.theme in main.py."
                if status == 422 else "")
        st.session_state.theme_message = ("error", f"Couldn't save the {choice} theme ({status}).{hint}")


def theme_picker(label="App theme"):
    """A theme dropdown for the profile page. Picking a theme changes the whole site and saves it."""
    _ensure_theme()
    key = "profile_theme_selector"
    st.session_state[key] = st.session_state.app_theme  # always show the theme that is really active
    st.selectbox(label, THEMES, key=key, on_change=_select_theme, args=(key,),
                 help="Changes the colors of the whole site and is saved to your account.")
    message = st.session_state.pop("theme_message", None)
    if message:
        (st.success if message[0] == "success" else st.error)(message[1])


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
        f"<style>:root {{ {' '.join(variables)} }}{THEME_CSS}{THEME_EXTRA_CSS.get(st.session_state.app_theme, '')}</style>",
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
            try:  # a keyed container gives the CSS something to target (see the chat message rule in THEME_CSS)
                card = col.container(border=True, key=f"productcard_{key_prefix}_{p['id']}")
            except TypeError:  # older Streamlit without keyed containers
                card = col.container(border=True)
            with card:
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
