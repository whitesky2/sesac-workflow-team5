# 미니 프로젝트 2 팀 저장소

서울시 공공 강좌를 대화와 달력으로 찾고 비교하는 Streamlit 앱입니다. 현재 검색 자료는 광진구 자치회관 강좌에 한정되어 있습니다. 다른 자치구의 강좌와 공공데이터 API 실시간 연동은 아직 제공하지 않습니다.

## 파일 안내

| 구분 | 파일 또는 폴더 | 하는 일 |
|---|---|---|
| 설계 | design.md | 현재 기능과 질문 그래프 설계 |
| 규칙 | AGENTS.md | 팀 작업 규칙과 근거 표시 규칙 |
| 문서 | data/docs/ | 강좌 원본과 앱 검색용 텍스트 |
| 공고 | data/gwangjin_enrollment_notices.json | 일부 강좌의 공식 모집 정보 |
| 기록 | check_log.md | 질문 실행 기록과 수정 후 회귀 검사 |
| 앱 | app.py, graph.py, nodes.py | Streamlit 요청 처리와 LangGraph 질문 처리 |
| 화면 | mockup/ | 달력·채팅 화면 및 브라우저 요청 연결 |
| 데이터베이스 | chat_store.py, supabase/migrations/ | 대화 기록과 신청 시작 알림 저장 |

## 배포 앱

[서울시 공공 강좌 탐색 도우미](https://sesac-workflow-team5-loudkzxtatam96pga7tznp.streamlit.app/)

## 로컬 실행

Python 3.12와 `uv`를 설치한 뒤 저장소 루트에서 실행합니다.

```sh
uv sync
```

루트에 `.env` 파일을 만들고 아래 환경 변수 이름을 설정합니다. 실제 키와 접속 주소는 저장소에 올리지 않습니다.

```dotenv
UPSTAGE_API_KEY=
SUPABASE_DB_URL=
TIMELY_APIKEY=
```

`UPSTAGE_API_KEY`는 채팅에 필요합니다. `TIMELY_APIKEY`가 없으면 질문 분류에 Upstage 모델을 사용합니다. `SUPABASE_DB_URL`은 벡터 검색, 지난 채팅, 신청 알림에 필요합니다. DB가 연결되지 않으면 앱은 파일 자료로 검색하지만 대화 기록과 알림을 저장하지 않습니다.

벡터 검색을 사용하려면 DB 연결을 설정한 뒤 강좌 문서를 적재합니다. DB 적재는 자동 실행되지 않습니다.

```sh
uv run python -c "from tools import embed_and_store_courses; print(embed_and_store_courses())"
```

앱을 실행합니다.

```sh
uv run streamlit run app.py
```

Streamlit Community Cloud에서는 `.env` 대신 앱의 Secrets에 같은 환경 변수 이름을 설정합니다.

## 테스트

외부 모델과 DB 연결 없이 로컬 회귀 테스트를 실행합니다.

```sh
uv run python -m unittest discover -s tests -v
```

## 질문 실행 기록

`check_log.md`에 질문 유형별 실행 결과와 수정 후 자동 검사 결과를 기록합니다. 기록에 나온 불일치와 이후 반영한 수정은 해당 표의 설명을 참고해 주세요.

## 제출 전 확인

- [ ] 배포 앱에서 문서 질문에 근거가 붙고 문서 밖 질문에는 확인처가 안내됩니다
- [ ] 질문 6개와 답 대조 결과를 check_log.md에 기록했습니다
- [ ] 팀원마다 PR을 열고 리뷰 지적과 시연 점검 내용을 반영했습니다
- [ ] API 키와 DB 접속 주소를 저장소에 올리지 않았습니다
