"""Pieces of the account UI that more than one page uses."""
import streamlit as st

import api
import api_auth

GOOGLE_BUTTON_CSS = """
<style>
/* The theme's variables (--surface, --text, --accent) keep the button readable in every theme.
   The values after the commas are the fallback if no theme is loaded. */
.stApp a.google-btn {
    display: block; text-align: center; padding: 0.55rem 1rem; margin: 0.25rem 0 0.75rem 0;
    border: 2px solid var(--accent, #747775) !important; border-radius: 8px;
    background: var(--surface, #ffffff) !important;
    color: var(--text, #1f1f1f) !important; font-weight: 600; text-decoration: none !important;
}
.stApp a.google-btn:hover {
    background: var(--accent, #f2f2f2) !important; color: var(--accent_text, #1f1f1f) !important;
}
</style>
"""


def google_button(url, label):
    """A link styled like a button. target=_self keeps everything in the same tab."""
    st.markdown(GOOGLE_BUTTON_CSS + f'<a class="google-btn" href="{url}" target="_self">{label}</a>',
                unsafe_allow_html=True)


def account_security_section():
    """Account details, Google link, and password change. Drop this into any profile page."""
    r = api.get("/me/account")
    if not r.ok:
        st.error("Couldn't load your account details.")
        return
    acct = r.json()
    has_email = bool(acct["email"] and acct["email_verified"])

    st.subheader("Account")
    st.markdown(f"**Username:** {acct['username']}")
    st.caption("This is the name people use to invite you to projects, tag included.")
    if has_email:
        st.markdown(f"**Email:** {acct['email']} ✓ verified")
    else:
        st.warning("This account has no verified email yet. Link your Google account to add one, "
                   "so you can reset your password by email.")
    if acct["google_linked"]:
        st.markdown("**Google:** linked ✓")
    else:
        url = api_auth.google_link_url()
        if url:
            google_button(url, "Link your Google account")
        else:
            st.caption("Google sign-in isn't set up on this server.")

    st.divider()
    st.subheader("Change password" if acct["has_password"] else "Set a password")

    if not has_email:
        # Older accounts without an email can still change a password the old way
        st.caption("Link your Google account above to change your password with an emailed code instead.")
        with st.form("pw_old_form"):
            current = st.text_input("Current password", type="password")
            new_pw = st.text_input("New password (8+ characters)", type="password")
            confirm = st.text_input("Confirm new password", type="password")
            if st.form_submit_button("Change password"):
                if not (current and new_pw):
                    st.error("Fill in every field.")
                elif new_pw != confirm:
                    st.error("The two new passwords don't match.")
                else:
                    ok, msg = api.change_password(current, new_pw)
                    (st.success if ok else st.error)(msg)
        return

    hint = st.session_state.get("pw_change_hint")
    if hint is None:
        st.write("For your security, we'll email a 6-digit code before the password is changed.")
        if st.button("Email me a code"):
            ok, result = api_auth.request_change_code()
            if ok:
                st.session_state.pw_change_hint = result
                st.rerun()
            else:
                st.error(result)
        return

    st.success(f"We sent a code to {hint}. It expires in 10 minutes.")
    with st.form("pw_change_form"):
        code = st.text_input("6-digit code", max_chars=10)
        new_pw = st.text_input("New password (8+ characters)", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submitted = st.form_submit_button("Update password")
    if submitted:
        if not (code and new_pw):
            st.error("Enter the code and a new password.")
        elif new_pw != confirm:
            st.error("The two passwords don't match.")
        else:
            ok, msg = api_auth.confirm_change_code(code, new_pw)
            if ok:
                st.session_state.pop("pw_change_hint", None)
                st.success("Password updated. You can now log in with it.")
            else:
                st.error(msg)
    if st.button("Send a new code"):
        ok, result = api_auth.request_change_code()
        (st.toast("New code sent") if ok else st.error(result))
