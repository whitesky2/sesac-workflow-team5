from base64 import b64encode
from pathlib import Path

import streamlit as st


st.set_page_config(page_title="동네배움 | 서울 강좌 상담", layout="wide")
st.html("""
<style>
[data-testid="stHeader"] {display: none}
[data-testid="stMainBlockContainer"] {padding: 0; max-width: 100%}
[data-testid="stMainBlockContainer"] iframe {display: block; height: 100dvh !important;}
</style>
""")

# 브라우저에서 바로 여는 시안과 Streamlit에서 같은 화면을 보여 줍니다.
assets = Path(__file__).parent / "mockup"
page = (assets / "index.html").read_text(encoding="utf-8")
for script in ("courses.js", "screen.js"):
    source = (assets / script).read_text(encoding="utf-8")
    page = page.replace(f'<script src="{script}"></script>', f"<script>{source}</script>")
picture = b64encode((assets / "clay.webp").read_bytes()).decode("ascii")
page = page.replace('url("clay.webp")', f'url("data:image/webp;base64,{picture}")')
st.iframe(page, alt="동네배움 서울 강좌 상담")
