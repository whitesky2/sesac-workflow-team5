"""광진구 강좌 신청 달력을 Streamlit에서 표시한다."""

import json
from base64 import b64encode
from pathlib import Path

import streamlit as st

from tools import parse_course_file

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "mockup"
CATEGORY_LABELS = {"건강/운동": "운동", "외국어": "어학"}
PROMPT: str = """"""


def build_page(records: list[dict[str, str]]) -> str:
    """강좌 레코드와 화면 자원을 담은 달력 HTML을 만든다."""
    courses = [
        {
            "id": int(row["번호"]),
            "name": row["강좌명"],
            "district": "광진구",
            "area": row["지역"],
            "category": CATEGORY_LABELS.get(row["분류"], row["분류"]),
            "fee": int(row["수강료"]),
            "hours": row["운영시간"],
            "enrol": row["접수기간"],
            "term": row["교육기간"],
            "room": row["강의실"],
        }
        for row in records
    ]
    # 강좌명에 HTML 태그가 들어 있어도 JSON 요소의 끝으로 해석되지 않게 한다.
    course_json = json.dumps(courses, ensure_ascii=False).replace("<", "\\u003c")
    page = (ASSETS / "index.html").read_text(encoding="utf-8")
    script = (ASSETS / "screen.js").read_text(encoding="utf-8")
    picture = b64encode((ASSETS / "clay.webp").read_bytes()).decode("ascii")
    page = page.replace('url("clay.webp")', f'url("data:image/webp;base64,{picture}")')
    page = page.replace('<script src="screen.js"></script>', f"<script>{script}</script>")
    return page.replace('id="course-data">[]', f'id="course-data">{course_json}', 1)


def main() -> None:
    """Streamlit 앱을 설정하고 강좌 달력을 표시한다."""
    st.set_page_config(page_title="동네배움 | 서울 강좌 상담", layout="wide")
    st.html("""
    <style>
    [data-testid="stHeader"] {display: none}
    [data-testid="stMainBlockContainer"] {padding: 0; max-width: 100%}
    [data-testid="stMainBlockContainer"] iframe {display: block; height: 100dvh !important;}
    </style>
    """)
    st.iframe(build_page(parse_course_file()), alt="동네배움 서울 강좌 상담")


if __name__ == "__main__":
    main()
