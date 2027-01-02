import streamlit as st

st.set_page_config(page_title="Tech Trends", page_icon="📡", layout="wide")
st.title("Tech Trends")
radar, assistant = st.tabs(
    ["Technology Radar", "AI Assistant"], key="section", on_change="rerun"
)

if radar.open:
    from tech_trends.ui.technology_radar import render

    with radar:
        render()
elif assistant.open:
    from tech_trends.ui.rag_assistant import render

    with assistant:
        render()
