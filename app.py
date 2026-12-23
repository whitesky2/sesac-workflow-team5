"""Streamlit 화면 초안."""

import streamlit as st

from course_app.graph import initial_state

st.set_page_config(page_title="지역 강좌 안내")
st.title("지역 강좌 안내")
st.info("현재는 팀별 구현을 위한 초안으로, 강좌 검색과 알림 등록은 아직 동작하지 않습니다.")

if "conversation_state" not in st.session_state:
    st.session_state.conversation_state = initial_state()

question = st.chat_input("찾고 싶은 강좌를 입력해 주세요")
if question:
    st.chat_message("user").write(question)
    st.chat_message("assistant").write("강좌 안내 기능을 준비하고 있습니다.")
    # TODO: 그래프를 실행하고 반환된 대화 상태를 세션에 저장한다.

with st.expander("실행 기록"):
    state = st.session_state.conversation_state
    st.write("지난 노드:", " → ".join(state["visited_nodes"]) or "없음")
    st.write("호출한 도구:", ", ".join(state["called_tools"]) or "없음")
