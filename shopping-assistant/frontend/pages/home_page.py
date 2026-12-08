import streamlit as st

import api
from components import AVATAR_CSS, face_path, mascot_error, product_cards

ASSISTANT_AVATAR = face_path("content_square")  # the happy robot answers your questions

st.markdown(AVATAR_CSS, unsafe_allow_html=True)
st.title("Your AI shopping assistant")
st.caption("Tell the agents what you need. They will interpret your request, apply your preferences, and rank matching products.")

with st.container(border=True):
    st.markdown("**Try asking**")
    examples = [
        "Laptop",
        "Can you find some shoes",
        "I'm looking for a new phone",
    ]
    cols = st.columns(len(examples))
    for i, example in enumerate(examples):
        if cols[i].button(example, key=f"example_{i}", use_container_width=True):
            st.session_state.pending_shopping_query = example

if "shopping_history" not in st.session_state:
    st.session_state.shopping_history = []

for index, message in enumerate(st.session_state.shopping_history):
    face = message.get("face")  # "judging" when nothing was found, "distraught" when the search failed
    avatar = (face_path(f"{face}_square") or ASSISTANT_AVATAR) if face else ASSISTANT_AVATAR
    with st.chat_message(message["role"], avatar=avatar if message["role"] == "assistant" else None):
        st.write(message["content"])
        if message.get("agents"):
            with st.expander("How your shopping agents worked", expanded=False):
                for agent in message["agents"]:
                    st.markdown(f"**{agent['name']}** · {agent['status'].title()}")
                    st.caption(agent["task"])
        if message.get("products") is not None and not message.get("face"):  # the face already says "nothing found"
            if message.get("personalized"):
                st.caption(":material/auto_awesome: Ranked using your saved shopping profile")
            product_cards(message["products"], key_prefix=f"agent_chat_{index}")
            if message.get("query") and st.button("Save this search", key=f"save_query_{index}"):
                saved = api.save_search(message["query"])
                if saved.status_code == 201:
                    st.success("Search saved.")
                elif saved.status_code == 409:
                    st.info("This search is already saved.")
                else:
                    mascot_error("Couldn't save this search. Please try again.")

query = st.session_state.pop("pending_shopping_query", None) or st.chat_input("What are you shopping for?")
if query and query.strip():
    query = query.strip()
    st.session_state.shopping_history.append({"role": "user", "content": query})
    try:
        with st.spinner("Your shopping agents are researching products..."):
            response = api.shop_with_agents(query, limit=9)
    except RuntimeError as exc:
        mascot_error(str(exc))
        st.stop()
    if response.ok:
        data = response.json()
        products = data.get("results", [])
        reply = data.get("interpretation") or (
            f"I found {len(products)} matching products." if products else
            "I couldn't find a match. Try changing the product type or budget."
        )
        st.session_state.shopping_history.append({
            "role": "assistant",
            "content": reply,
            "query": query,
            "products": products,
            "agents": data.get("agents", []),
            "personalized": data.get("personalized", False),
            "face": None if products else "judging",
        })
    else:
        try:
            detail = response.json().get("detail", "The shopping service is unavailable.")
        except ValueError:
            detail = "The shopping service returned an unexpected response."
        st.session_state.shopping_history.append({
            "role": "assistant",
            "content": f"I couldn't complete that search: {detail}",
            "products": [],
            "face": "distraught",
        })
    st.rerun()
