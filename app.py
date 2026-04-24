import streamlit as st
from core.processor import extract_text_from_image, parse_with_ollama, sanitize_date
from core.memory import init_dbs, save_receipt_data, get_all_receipts, get_current_month_total, get_total_spend, reset_dbs
from core.agent import build_agent, run_agent
import os
import tempfile

st.set_page_config(page_title="Expense AI", page_icon="💰", layout="wide")

# Custom UI Styling
st.markdown("""
    <style>
    .main { background-color: #f8f9fa; }
    .stMetric { background-color: #ffffff; padding: 15px; border-radius: 10px; box-shadow: 0 2px 4px rgba(0,0,0,0.05); }
    .stButton>button { border-radius: 5px; }
    </style>
""", unsafe_allow_html=True)

init_dbs()

if "messages" not in st.session_state:
    st.session_state.messages = []

def _init_agent():
    try:
        st.session_state.agent = build_agent()
    except Exception as e:
        st.session_state.agent = None
        st.error(f"Agent Init Failed: {e}")

if "agent" not in st.session_state:
    with st.spinner("Waking up the agent..."):
        _init_agent()

# --- SIDEBAR ---
with st.sidebar:
    st.title("Insights")
    st.markdown("---")
    month_total = get_current_month_total()
    all_time_total = get_total_spend()
    st.metric(label="Month Spending", value=f"₹{month_total:,.2f}")
    st.metric(label="Total Lifetime", value=f"₹{all_time_total:,.2f}")
    st.markdown("---")

    df = get_all_receipts()
    if not df.empty:
        st.subheader("Category Split")
        chart_data = df.groupby("category")["total"].sum()
        st.bar_chart(chart_data)

    st.markdown("---")
    if st.button("Reset AI Agent", use_container_width=True):
        _init_agent()
        st.toast("Agent refreshed!")
    if st.button("Clear Chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()
    if st.button("Wipe Database", use_container_width=True):
        reset_dbs()
        st.session_state.messages = []
        st.rerun()

st.title("AI Expense Tracker")
tab_upload, tab_chat, tab_history = st.tabs(["Upload", "Chat Assistant", "History"])

# --- TAB 1: UPLOAD ---
with tab_upload:
    st.subheader("Process New Receipt")
    uploaded_file = st.file_uploader("", type=["png", "jpg", "jpeg"])

    if uploaded_file:
        col_img, col_data = st.columns([1, 1.5])
        with col_img:
            st.image(uploaded_file, use_container_width=True)

        tmp_path = os.path.join(tempfile.gettempdir(), "receipt_upload.jpg")
        with open(tmp_path, "wb") as f:
            f.write(uploaded_file.getbuffer())

        with col_data:
            file_key = f"{uploaded_file.name}_{uploaded_file.size}"
            if "current_file_key" not in st.session_state or st.session_state.current_file_key != file_key:
                st.session_state.current_file_key = file_key
                with st.status("Analyzing...", expanded=True) as status:
                    raw_text = extract_text_from_image(tmp_path)
                    structured_data = parse_with_ollama(raw_text) if raw_text else None
                    status.update(label="Analysis Finished!", state="complete", expanded=False)
                st.session_state.raw_text = raw_text
                st.session_state.structured_data = structured_data

            raw_text = st.session_state.raw_text
            data = st.session_state.structured_data

            if not raw_text:
                st.error("No text found.")
            elif data:
                with st.expander("View Scanned Text"):
                    st.text(raw_text)

                c1, c2, c3 = st.columns(3)
                with c1:
                    merchant = st.text_input("Merchant", data.get("merchant", ""))
                    # The user sees the normalized date, but can edit it
                    date_val = st.text_input("Date", data.get("date", ""))
                with c2:
                    total = st.number_input("Amount", value=float(data.get("total", 0.0)))
                    currency = st.text_input("Currency", data.get("currency", "₹"))
                with c3:
                    cats = ["Food", "Transport", "Shopping", "Utilities", "Other"]
                    def_cat = data.get("category", "Other")
                    category = st.selectbox("Category", cats, index=cats.index(def_cat) if def_cat in cats else 4)

                if st.button("Confirm & Save", type="primary", use_container_width=True):
                    # Final normalization check before DB save
                    final_date = sanitize_date(date_val)
                    final_data = {
                        "merchant": merchant, "date": final_date, 
                        "total": total, "currency": currency, "category": category
                    }
                    save_receipt_data(raw_text, final_data)
                    st.success(f"Saved to {final_date}!")
                    st.rerun()

# --- TAB 2: CHAT ---
with tab_chat:
    chat_container = st.container(height=450)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    if user_input := st.chat_input("Ask about your spending..."):
        st.session_state.messages.append({"role": "user", "content": user_input})
        with chat_container:
            with st.chat_message("user"):
                st.markdown(user_input)
            with st.chat_message("assistant"):
                if st.session_state.agent is None:
                    response = "Agent unavailable."
                else:
                    with st.spinner("Thinking..."):
                        response = run_agent(st.session_state.agent, user_input, st.session_state.messages[:-1])
                st.markdown(response)
        st.session_state.messages.append({"role": "assistant", "content": response})

# --- TAB 3: HISTORY ---
with tab_history:
    st.subheader("Transaction Log")
    df = get_all_receipts()
    if not df.empty:
        # Sort by date so history looks clean
        df = df.sort_values(by="date", ascending=False)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No records found.")