import streamlit as st

from graph import evidence_routes, graph, intent_routes, recommendation_routes, search_routes


st.set_page_config(page_title="조건 비교·추천 그래프")
st.title("조건 비교·추천 그래프")
st.caption("조건은 하나만 지정해도 됩니다. 검색 결과에 근거가 있을 때만 추천합니다.")

# 컴파일된 그래프의 실제 엣지로 구조도를 그린다.
structure = graph.get_graph()
routes_by_node = {
    "질문 분류": intent_routes,
    "강좌 검색": search_routes,
    "근거 확인": evidence_routes,
    "조건 비교·추천": recommendation_routes,
}
connections = []
for edge in structure.edges:
    label = edge.data or ""
    routes = routes_by_node.get(edge.source)
    if edge.conditional and routes:
        label = " / ".join(result for result, target in routes.items() if target == edge.target)
    connections.append(
        f'"{edge.source}" -> "{edge.target}" '
        f'[label="{label}" style={"dashed" if edge.conditional else "solid"}];'
    )
edges = "\n".join(connections)
dot = 'digraph { node [shape=box style=rounded]; ' + edges + ' }'
st.graphviz_chart(dot.replace("__start__", "START").replace("__end__", "END"))

with st.form("classify"):
    question = st.text_input("질문", value="광진구에서 평일 저녁에 들을 수 있는 6만 원 이하 요가 강좌 추천해줘")
    submitted = st.form_submit_button("그래프 실행")

st.caption("지금은 실행 검증을 위해 성별·연령대는 ‘선택 안 함’, 지역은 서울특별시 광진구로 둡니다.")

if submitted:
    if not question.strip():
        st.warning("질문을 입력해 주세요.")
    else:
        initial_state = {
            "gender": "선택 안 함",
            "age_group": "선택 안 함",
            "city": "서울특별시",
            "district": "광진구",
            "question": question,
        }
        try:
            with st.spinner("그래프를 실행하고 있어요."):
                result = initial_state.copy()
                visited = []
                # 실제 완료된 노드와 State 변경값을 순서대로 받는다.
                for update in graph.stream(initial_state, stream_mode="updates"):
                    for node, changes in update.items():
                        visited.append(node)
                        result.update(changes)
        except ValueError as error:
            st.error(str(error))
        except Exception:
            st.error("모델 호출에 실패했습니다. API 설정과 서비스 연결 상태를 확인해 주세요.")
        else:
            st.success(f"분류 결과 · {result['intent']}")
            st.caption("지난 노드 · " + " → ".join(visited))
            st.caption("호출한 팀 도구 · " + (", ".join(result.get("called_tools", [])) or "없음"))
            if "conditions" in result:
                st.write("추출된 조건")
                labels = {
                    "course_type": "강좌 종류",
                    "days": "요일",
                    "time": "시간",
                    "budget": "예산",
                }
                st.table([
                    {"항목": label, "추출값": result["conditions"][key] or "지정 안 함"}
                    for key, label in labels.items()
                ])
            if "search_status" in result:
                st.info(result["search_status"])
            if "has_evidence" in result:
                if result["has_evidence"] is True:
                    st.success("근거 있음")
                else:
                    st.warning("근거 없음")
                st.write(result["evidence_reason"])
            if "recommendation_message" in result:
                st.write(result["recommendation_message"])
                for item in result["recommendations"]:
                    st.markdown(f"**{item['course'].get('강좌명', '강좌')}** {item['source']}")
                    st.write(item["reason"])
            if result.get("enrollment_guides"):
                st.subheader("모집·신청 안내")
                for guide in result["enrollment_guides"]:
                    st.markdown(f"**{guide['course_name']}** {guide['source']}")
                    if guide["details"]:
                        st.table([
                            {"항목": label, "내용": value}
                            for label, value in guide["details"].items()
                        ])
                    if guide["application_url"]:
                        st.link_button("신청 페이지 열기", guide["application_url"])
                    if guide.get("notice_url"):
                        st.caption("공식 모집 정보 출처 · " + guide["notice_source"])
                        st.link_button("공식 모집 공고 열기", guide["notice_url"])
                    if guide.get("programs_url"):
                        st.link_button("광진구 자치회관 프로그램 신청 목록", guide["programs_url"])
                    if guide["missing_fields"]:
                        missing = ", ".join(guide["missing_fields"])
                        st.caption(f"{missing} 정보는 자료에서 찾지 못했습니다. 해당 기관의 공식 강좌 안내 페이지에서 확인해 주세요.")
            if "answer" in result:
                st.write(result["answer"])
            with st.expander("실행 후 State 확인"):
                st.json(result)
