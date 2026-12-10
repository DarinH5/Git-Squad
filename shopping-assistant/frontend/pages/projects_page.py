import streamlit as st

import api
import api_auth
from components import mascot_empty, mascot_error, product_cards
from components_project import FILTER_HOVER_CSS, NOTE_BUTTON_CSS, show_flash

# Manages the session state for the currently open project.
if "open_project" not in st.session_state:
    st.session_state.open_project = None  # None = show the grid of projects


def error_detail(response, fallback):
    """Pull the backend's error message out of a failed response."""
    try:
        return response.json().get("detail", fallback)
    except ValueError:
        return fallback


# Invitations other people have sent you. Shown at the top of the project list.
def show_invitations():
    r = api.get("/invites")
    if not r.ok or not r.json():
        return
    st.subheader("Invitations")
    for inv in r.json():
        with st.container(border=True):
            c1, c2, c3 = st.columns([5, 1, 1])
            c1.markdown(f"**{inv['invited_by']}** invited you to **{inv['project_name']}**")
            if c2.button("Accept", key=f"accept_{inv['project_id']}", type="primary"):
                api.post(f"/invites/{inv['project_id']}/accept")
                st.rerun()
            if c3.button("Decline", key=f"decline_{inv['project_id']}"):
                api.post(f"/invites/{inv['project_id']}/decline")
                st.rerun()


# Page for managing projects (named groups of products) in the frontend.
def show_project_list():
    st.title("Projects")
    show_invitations()

    #How a user can create a new project
    with st.form("new_project", clear_on_submit=True):
        name = st.text_input("New project name", placeholder="e.g. Camping trip")
        if st.form_submit_button("Create project"):
            if not name.strip():
                st.error("Give the project a name.")
            else:
                r = api.post("/projects", body={"name": name.strip()})
                if r.ok:
                    st.toast(f"Created '{name.strip()}'")
                    st.rerun()
                else:
                    mascot_error(f"Couldn't create project ({r.status_code})")

    #Sends a request to the backend to get the list of projects for the current user.
    r = api.get("/projects")
    if not r.ok:
        mascot_error(f"Couldn't load projects ({r.status_code})")
        return
    projects = r.json()
    if not projects:
        mascot_empty("No projects yet. Create one above, then add products from the Browse page.")
        return

    if "bought_count" not in projects[0]:
        st.warning("Your backend is missing the checklist update, so purchase progress is hidden. "
                   "Replace backend/sharing.py with the newest version and restart the backend.")

    show_thumbs = st.toggle("Show thumbnails", value=True)
    per_row = 3
    for start in range(0, len(projects), per_row):
        cols = st.columns(per_row)
        for col, p in zip(cols, projects[start:start + per_row]):
            with col.container(border=True):
                st.markdown(f"### {p['name']}")
                if not p["is_owner"]:
                    st.caption(f"Shared by {p['owner']}")
                elif p["shared_with"] > 0:
                    st.caption(f"Shared with {p['shared_with']} {'person' if p['shared_with'] == 1 else 'people'}")
                st.markdown(f"**Budget needed: ${p['total_price']:,.2f}**")
                count = p["item_count"]
                st.caption(f"{count} item{'s' if count != 1 else ''}")
                if count and "bought_count" in p:
                    st.progress(p["bought_count"] / count)
                    st.caption(f"{p['bought_count']} of {count} bought · ${p['spent']:,.2f} spent")

                #Shows thumbnails
                if show_thumbs:
                    thumbs = p["thumbnails"]
                    if thumbs:
                        st.image(thumbs, width=60)  # small row of item pictures

                        # If there are more items than thumbnails, show a "+N more" caption
                        if count > len(thumbs):
                            st.caption(f"+{count - len(thumbs)} more")
                    elif count == 0:
                        st.caption("Empty so far")

                #If the user clicks "Open", set the open_project session state and rerun the app.
                bcol1, bcol2 = st.columns([2, 2])
                with bcol1:
                    if st.button("Open", key=f"open_proj_{p['id']}"):
                        st.session_state.open_project = p["id"]
                        st.rerun()
                with bcol2:
                    # Deleting removes the project for everyone, so ask first. Members can only leave.
                    if p["is_owner"]:
                        with st.popover("Delete"):
                            st.write("Delete this project for everyone?")
                            if st.button("Yes, delete", key=f"confirm_delete_{p['id']}"):
                                api.delete(f"/projects/{p['id']}")
                                st.session_state.open_project = None
                                st.rerun()
                    else:
                        with st.popover("Leave"):
                            st.write("Leave this shared project?")
                            if st.button("Yes, leave", key=f"confirm_leave_{p['id']}"):
                                api.delete(f"/projects/{p['id']}/members/{api_auth.handle_in_path(st.session_state.username)}")
                                st.rerun()


# Who is in the project, plus remove / cancel buttons for the owner.
def show_members(project_id, is_owner):
    r = api.get(f"/projects/{project_id}/members")
    if not r.ok:
        return
    data = r.json()
    st.subheader("People")
    st.markdown(f"👑 **{data['owner']}** (owner)")
    for m in data["members"]:
        c1, c2 = st.columns([5, 1])
        label = "invited, hasn't answered yet" if m["status"] == "pending" else m["role"]
        c1.markdown(f"**{m['username']}** ({label})")
        if is_owner:
            button_text = "Cancel invite" if m["status"] == "pending" else "Remove"
            if c2.button(button_text, key=f"rm_member_{project_id}_{m['username']}"):
                api.delete(f"/projects/{project_id}/members/{api_auth.handle_in_path(m['username'])}")
                st.rerun()
    if not data["members"]:
        st.caption("Just you so far.")


# Page for viewing and managing the details of a single project.
# How the checklist can be ordered. The backend sends items newest first.
SORTS = ["Newest added", "Oldest added", "Price (low to high)", "Price (high to low)",
         "Name (A to Z)", "Rating (high to low)"]


def sort_items(items, sort_by):
    """Return the items in the chosen order. Items with no price or rating always go last."""
    def number_last(key, reverse):
        have = [i for i in items if isinstance(i.get(key), (int, float))]
        missing = [i for i in items if not isinstance(i.get(key), (int, float))]
        return sorted(have, key=lambda i: i[key], reverse=reverse) + missing

    if sort_by == "Oldest added":
        return list(reversed(items))
    if sort_by == "Price (low to high)":
        return number_last("price", False)
    if sort_by == "Price (high to low)":
        return number_last("price", True)
    if sort_by == "Rating (high to low)":
        return number_last("rating", True)
    if sort_by == "Name (A to Z)":
        return sorted(items, key=lambda i: (i.get("title") or "").lower())
    return list(items)


def show_project_detail(project_id):
    r = api.get(f"/projects/{project_id}/items")
    if not r.ok:  # deleted, you were removed, or not yours
        st.session_state.open_project = None
        st.rerun()
    data = r.json()
    summary = data.get("summary")
    if summary is None:  # an older backend that doesn't have the checklist
        if st.button("← All projects"):
            st.session_state.open_project = None
            st.rerun()
        st.warning("Your backend is missing the checklist update. Replace backend/sharing.py with the "
                   "newest version and restart the backend, then reload this page.")
        st.stop()
    project = data["project"]
    is_owner = project["role"] == "owner"
    results = data["results"]

    if st.button("← All projects"):
        st.session_state.open_project = None
        st.rerun()

    # Title on the left, Invite button on the right (only the owner can invite)
    t1, t2 = st.columns([4, 1])
    t1.title(project["name"])
    if not is_owner:
        t1.caption(f"Shared by {project['owner']}. You can add and remove items.")
    if is_owner:
        with t2.popover("Invite"):
            st.write("Invite someone by their username. They'll need to accept before they can see this project.")
            invitee = st.text_input("Username (with tag)", key=f"invite_name_{project_id}", placeholder="Alex#1234")
            if st.button("Send invite", key=f"send_invite_{project_id}", type="primary"):
                if not invitee.strip():
                    st.error("Enter a username.")
                else:
                    resp = api.post(f"/projects/{project_id}/invites", body={"username": invitee.strip()})
                    if resp.ok:
                        st.toast(f"Invitation sent to {invitee.strip()}")
                        st.rerun()
                    else:
                        mascot_error(error_detail(resp, "Couldn't send the invitation."))

    st.markdown(NOTE_BUTTON_CSS + FILTER_HOVER_CSS, unsafe_allow_html=True)
    show_flash()  # for example "Jane#4821 is already buying this."
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Bought", f"{summary['bought_count']} of {summary['item_count']}")
    m2.metric("Spent so far", f"${summary['spent']:,.2f}")
    m3.metric("Still to buy", f"${summary['remaining']:,.2f}")
    m4.metric("Budget needed", f"${summary['total']:,.2f}")
    if summary["item_count"]:
        percent = round(100 * summary["bought_count"] / summary["item_count"])
        st.progress(summary["bought_count"] / summary["item_count"],
                    text=f"{summary['bought_count']} of {summary['item_count']} bought ({percent}%)")
        st.caption(f"{summary['claimed_count']} claimed, waiting to be bought")

    if results:
        # Filter the checklist. The numbers in the labels are live counts.
        wanted = {"All": None, "Still needed": "available", "Claimed": "claimed", "Bought": "bought"}
        icons = {"All": ":material/list:", "Still needed": ":material/shopping_cart:",
                 "Claimed": ":material/person:", "Bought": ":material/check_circle:"}
        labels = {
            name: f"{icons[name]} {name} ({len([i for i in results if status is None or i['status'] == status])})"
            for name, status in wanted.items()
        }
        f1, f2 = st.columns([5, 2])
        choice = f1.radio("Show", list(labels), format_func=lambda n: labels[n], horizontal=True,
                          key=f"filter_{project_id}", label_visibility="collapsed")
        sort_by = f2.selectbox("Sort by", list(SORTS), key=f"sort_{project_id}", label_visibility="collapsed",
                               format_func=lambda n: f"Sort: {n}")
        shown = [i for i in results if wanted[choice] is None or i["status"] == wanted[choice]]
        shown = sort_items(shown, sort_by)
        if shown:
            product_cards(shown, key_prefix=f"proj{project_id}", mode="project",
                          project_id=project_id, is_owner=is_owner)
        else:
            mascot_empty(f"Nothing under '{choice}'.")
    else:
        mascot_empty("This project is empty. Use 'Add to project' on a product card.")

    st.divider()
    show_members(project_id, is_owner)

    st.divider()
    if is_owner:
        with st.popover("Delete this project"):
            st.write("Delete this project for everyone?")
            if st.button("Yes, delete", key=f"confirm_delete_detail_{project_id}"):
                api.delete(f"/projects/{project_id}")
                st.session_state.open_project = None
                st.rerun()
    else:
        with st.popover("Leave this project"):
            st.write("Leave this shared project?")
            if st.button("Yes, leave", key=f"confirm_leave_detail_{project_id}"):
                api.delete(f"/projects/{project_id}/members/{api_auth.handle_in_path(st.session_state.username)}")
                st.session_state.open_project = None
                st.rerun()


if st.session_state.open_project is None:
    show_project_list()
else:
    show_project_detail(st.session_state.open_project)
