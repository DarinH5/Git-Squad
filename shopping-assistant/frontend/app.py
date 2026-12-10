"""Streamlit entry point for the AI Shopping Assistant."""
from pathlib import Path

import streamlit as st
import api
import components

# The browser tab icon: the robot's head (assets/favicon.png). Falls back to Streamlit's default if the file is missing.
_favicon = Path(__file__).resolve().parent / "assets" / "favicon.png"
st.set_page_config(page_title="Shopwise AI", page_icon=str(_favicon) if _favicon.exists() else None,
                   layout="wide", initial_sidebar_state="expanded")

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

login_page = st.Page("pages/login_page.py", title="Sign in", icon=":material/login:", default=True)
recover_page = st.Page("pages/recover_page.py", title="Recover account", icon=":material/lock_reset:")
home_page = st.Page("pages/home_page.py", title="AI Shopping", icon=":material/auto_awesome:", default=True)
products_page = st.Page("pages/products_page.py", title="Explore", icon=":material/storefront:")
chatbot_page = st.Page("pages/chatbot_page.py", title="Saved searches", icon=":material/bookmark:")
projects_page = st.Page("pages/projects_page.py", title="Collections", icon=":material/bookmarks:")
profile_page = st.Page("pages/profile_page.py", title="My profile", icon=":material/person:")
faq_page = st.Page("pages/faq_page.py", title="Help", icon=":material/help_outline:")

if st.session_state.logged_in:
    with st.sidebar:
        st.markdown("## Shopwise AI")
        st.caption("Personal shopping, powered by agents")
        st.divider()
        st.write(f"Signed in as **{st.session_state.username}**")
        if st.button("Log out", use_container_width=True):
            api.logout()
            st.rerun()
        st.caption("Personalized product discovery")
        with st.expander("Developer tools"):
            backend_url = api.API
            st.caption(f"Backend: {backend_url}")
            st.markdown(f"[API documentation]({backend_url}/docs)")
    try:  # how many invitations are waiting for an answer
        invites = api.get("/invites")
        pending_invites = len(invites.json()) if invites.ok else 0
    except Exception:
        pending_invites = 0
    pg = st.navigation({
        "SHOP": [home_page, products_page, chatbot_page, projects_page],
        "ACCOUNT": [profile_page, faq_page],
    })
else:
    st.markdown("""<style>
    [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
    [data-testid="collapsedControl"] { display: none !important; }
    </style>""", unsafe_allow_html=True)
    pg = st.navigation([login_page, recover_page], position="hidden")

# Themes: load the saved theme once after sign-in, then paint the current theme on every run
components.load_profile_theme()
components.apply_theme()
if st.session_state.logged_in:
    components.invite_badge(pending_invites)
pg.run()
