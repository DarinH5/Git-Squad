import streamlit as st

import api
from components import product_cards

st.title("Your AI shopping assistant")
st.caption("Tell the agents what you need. They will interpret your request, apply your preferences, and rank matching products.")


def _display_intent(intent):
    """Show the structured interpretation so shoppers can verify the request."""
    if not isinstance(intent, dict):
        return
    with st.expander("What I understood", expanded=False):
        st.caption(intent.get("explanation") or "Structured interpretation of your shopping request")
        left, right = st.columns(2)
        left.markdown("**Search terms**")
        left.write(intent.get("keywords") or "Not identified")
        left.markdown("**Category**")
        left.write(intent.get("category") or "Any category")
        minimum, maximum = intent.get("min_price"), intent.get("max_price")
        left.markdown("**Budget**")
        if minimum is not None and maximum is not None:
            left.write(f"${minimum:,.2f}–${maximum:,.2f}")
        elif maximum is not None:
            left.write(f"Up to ${maximum:,.2f}")
        elif minimum is not None:
            left.write(f"From ${minimum:,.2f}")
        else:
            left.write("No budget specified")
        right.markdown("**Must-have features**")
        right.write(", ".join(intent.get("required_attributes", [])) or "None specified")
        right.markdown("**Preferred features**")
        right.write(", ".join(intent.get("preferred_attributes", [])) or "None specified")
        right.markdown("**Excluded features**")
        right.write(", ".join(intent.get("excluded_attributes", [])) or "None specified")
        right.markdown("**Preferred brands**")
        right.write(", ".join(intent.get("preferred_brands", [])) or "None specified")
        right.markdown("**Use cases**")
        right.write(", ".join(intent.get("use_cases", [])) or "Not specified")
        if intent.get("warnings"):
            for warning in intent["warnings"]:
                st.warning(warning)
        if intent.get("clarification_questions"):
            for question in intent["clarification_questions"]:
                st.info(question)


def _display_recommendation_summary(summary):
    """Surface transparent match counts and listing limitations."""
    if not isinstance(summary, dict):
        return
    total = summary.get("total", 0)
    matching = summary.get("matching", 0)
    excluded = summary.get("excluded", 0)
    st.caption(f"Request fit: {matching} of {total} results confirmed · {excluded} excluded by request")
    if summary.get("message"):
        st.caption(summary["message"])
    missing = summary.get("unconfirmed_required_attributes", [])
    if missing:
        st.caption("Listings that may need closer review: " + ", ".join(missing))

with st.container(border=True):
    st.markdown("**Try asking**")
    examples = [
        "Find wireless earbuds under $100",
        "I need a lightweight backpack for college",
        "Show me waterproof hiking gear",
    ]
    cols = st.columns(len(examples))
    for i, example in enumerate(examples):
        if cols[i].button(example, key=f"example_{i}", use_container_width=True):
            st.session_state.pending_shopping_query = example

if "shopping_history" not in st.session_state:
    st.session_state.shopping_history = []

for index, message in enumerate(st.session_state.shopping_history):
    with st.chat_message(message["role"]):
        st.write(message["content"])
        if message.get("agents"):
            with st.expander("How your shopping agents worked", expanded=False):
                for agent in message["agents"]:
                    st.markdown(f"**{agent['name']}** · {agent['status'].title()}")
                    st.caption(agent["task"])
        if message.get("products") is not None:
            _display_intent(message.get("intent"))
            _display_recommendation_summary(message.get("recommendation_summary"))
            if message.get("personalized"):
                st.caption("✨ Ranked using your saved shopping profile")
            product_cards(message["products"], key_prefix=f"agent_chat_{index}")
            if message.get("query") and st.button("Save this search", key=f"save_query_{index}"):
                saved = api.save_search(message["query"])
                if saved.status_code == 201:
                    st.success("Search saved.")
                elif saved.status_code == 409:
                    st.info("This search is already saved.")
                else:
                    st.error("Couldn't save this search. Please try again.")

query = st.session_state.pop("pending_shopping_query", None) or st.chat_input("What are you shopping for?")
if query and query.strip():
    query = query.strip()
    st.session_state.shopping_history.append({"role": "user", "content": query})
    try:
        with st.spinner("Your shopping agents are researching products..."):
            response = api.shop_with_agents(query, limit=9)
    except RuntimeError as exc:
        st.error(str(exc))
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
            "intent": data.get("intent"),
            "recommendation_summary": data.get("recommendation_summary"),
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
        })
    st.rerun()
