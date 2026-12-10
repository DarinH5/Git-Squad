import streamlit as st

st.title("Help & frequently asked questions")
st.caption("A quick guide to how Shopwise AI works.")


def faq(question, answer, expanded=False):
    with st.expander(question, expanded=expanded):
        st.write(answer)


st.subheader("Finding products")

faq(
    "How is AI Shopping different from Explore?",
    "Explore searches products using the filters you choose, such as keywords, category and price. "
    "AI Shopping understands a plain-language request like \"lightweight waterproof backpack under $80\", "
    "applies your saved shopping profile, searches the same products, and ranks the results. "
    "Open \"How your shopping agents worked\" under a reply to see what it did.",
    expanded=True,
)

faq(
    "Does the assistant work without Gemini?",
    "Yes. When Gemini isn't set up or is temporarily unavailable, the app falls back to a built-in "
    "request parser and ranking. You'll see a note saying so. Gemini can understand more complicated "
    "requests, but basic searches work without it.",
)

faq(
    "Where do the products and prices come from?",
    "Products come from eBay listings. Prices, availability and shipping can change at any time, so "
    "use the View button on a card to check the listing before you buy. In a test or demo setup the "
    "products may be sample data instead of real listings.",
)

faq(
    "What does \"Ranked using your saved shopping profile\" mean?",
    "Your results were ordered with your profile in mind: budget, preferred categories and brands, "
    "brands to avoid, and the words in your interests and notes. Matching cards show the reasons.",
)

faq(
    "What if the assistant finds nothing?",
    "The robot will tell you. Try fewer or broader words, a different category, or a higher maximum "
    "price. If your profile has a tight budget or many brands to avoid, loosening it can help too.",
)

faq(
    "Can I save a search?",
    "Yes. Use Save this search under the results in AI Shopping. Saved searches keeps them so you can "
    "run one again later, and you can delete the ones you no longer need.",
)

st.subheader("Collections and sharing")

faq(
    "How do collections work?",
    "A collection is a shopping list. Use Add to project on any product card to put it in a collection, "
    "or create a new one on the Collections page. Open a collection to see its items, the total price, "
    "and a progress bar showing how many have been bought.",
)

faq(
    "How do I share a collection?",
    "Open the collection and choose Invite, then enter the person's username (with their tag, for example "
    "Alex#1234). They see a number on Collections in the sidebar and can accept or decline. Once they accept "
    "they can add and remove items, claim them and mark them bought. Only the owner can invite or remove "
    "people and delete the collection. Anyone else can leave a shared collection at any time.",
)

faq(
    "What do Still needed, Claimed and Bought mean?",
    "They show who is buying what, so nobody buys the same thing twice. Press I'll buy this to claim an item, "
    "then Mark bought once you've purchased it. Release gives a claim back and Undo reverses a purchase. "
    "You can only change your own claims and purchases, but the owner can change anyone's.",
)

faq(
    "Can I add a note to an item, or sort the list?",
    "Yes. Every item has an Add note button for things like size, colour or a better price elsewhere. "
    "Everyone in the collection can read and edit it, and the last editor's name is shown. To reorder items, "
    "use the sort menu next to the Still needed, Claimed and Bought filters. You can sort by newest or oldest, "
    "price, name or rating.",
)

st.subheader("Your account")

faq(
    "How do I personalize recommendations?",
    "Open My profile and add a budget, preferred categories and brands, brands to avoid, retailers and "
    "shopping interests. Save, and new searches use them.",
)

faq(
    "How do I change the theme?",
    "Go to My profile, pick an option under App theme, and save. Your choice is remembered the next time "
    "you sign in.",
)

faq(
    "How do I sign in or create an account?",
    "On the login page you can continue with Google or use a username (or email) and a password. "
    "New accounts get a tag after the username, like Alex#1234, so people with the same name can be told "
    "apart. If you sign up with Google, a password is optional, and you can add one later in My profile.",
)

faq(
    "I forgot my password. How do I get back in?",
    "Choose Forgot password? on the login page, enter your email address, and we'll send a 6-digit code "
    "that works for 10 minutes. Enter it with a new password. Older accounts without an email can use "
    "the recovery code they were given. You can make a new recovery code in My profile, and a new one "
    "replaces the old one.",
)
