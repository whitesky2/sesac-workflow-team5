"""모델과 외부 검색을 모의 처리해 채팅 연결을 검사한다."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app
from nodes import search_courses
from tools import parse_course_file


class FakeModel:
    def invoke(self, messages):
        instruction, question = messages[0][1], messages[1][1]
        if instruction.startswith("사용자의 질문을 다음 세 가지"):
            content = "강좌정보 범위 밖" if "날씨" in question else "강좌 검색"
        elif instruction.startswith("사용자 질문에서 강좌 검색"):
            kind = "스포츠댄스" if "스포츠댄스" in question else "요가" if "요가" in question else None
            content = json.dumps({"course_type": kind, "days": None, "time": None, "budget": None})
        elif instruction.startswith("사용자 질문과 검색된"):
            content = '{"has_evidence": true, "reason": "원본에 관련 강좌가 있습니다."}'
        elif instruction.startswith("검색된 후보 강좌를"):
            content = '{"choices": [{"course_index": 1, "reason": "조건에 맞는 강좌입니다."}], "message": "추천 강좌입니다."}'
        else:
            raise AssertionError("알 수 없는 모델 요청")
        return SimpleNamespace(content=content)


class FakeClassifier:
    def invoke(self, request):
        question = request["state"]["question"]
        intent = "문서밖 질문 검색" if "날씨" in question else "강좌 문의"
        return SimpleNamespace(answers={"intent": SimpleNamespace(choice=intent)})


class ChatGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = parse_course_file()

    def setUp(self):
        self.settings = patch("nodes.load_service_settings")
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.model = patch("nodes.create_model", return_value=FakeModel())
        self.model.start()
        self.addCleanup(self.model.stop)
        self.classifier = patch("nodes.create_jev_model", return_value=FakeClassifier())
        self.classifier.start()
        self.addCleanup(self.classifier.stop)
        self.env = patch.dict(os.environ, {
            "SUPABASE_DB_URL": "", "TIMELY_APIKEY": "test", "TYPESAFE_API_KEY": "",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def chat(self, query, context=None):
        return app.run_chat(query, context or {}, self.records)

    def test_sports_dance_search(self):
        result = self.chat("스포츠댄스 듣고싶어")
        self.assertIn("강좌 검색", result["visited_nodes"])
        self.assertIn("근거 확인", result["visited_nodes"])
        self.assertTrue(result["course_ids"])
        self.assertTrue(all("스포츠댄스" in row["강좌명"] for row in self.records
                            if int(row["번호"]) in result["course_ids"]))
        self.assertEqual(result["context"]["last_course_ids"], result["course_ids"])

    def test_exercise_category_search_matches_category_and_area(self):
        result = search_courses({
            "question": "구의2동에서 들을 수 있는 운동 강좌를 찾아줘",
            "district": "광진구",
            "conditions": {"course_type": "운동", "days": None, "time": None, "budget": None},
        })
        selected = [row for row in self.records if row["번호"] in {c["번호"] for c in result["courses"]}]
        self.assertGreaterEqual(len(selected), 3)
        self.assertTrue(all(row["지역"] == "구의2동" for row in selected))
        self.assertTrue(all("운동" in row["분류"] for row in selected))

    def test_notification_request_does_not_register(self):
        result = self.chat("스포츠댄스 알림 등록해줘")
        self.assertIn("채팅 알림 안내", result["visited_nodes"])
        self.assertFalse(result["course_ids"])
        self.assertIn("알림 추가", result["answer"])

    def test_followup_uses_previous_order(self):
        first = self.chat("스포츠댄스 듣고싶어")
        second = self.chat("두 번째", first["context"])
        self.assertEqual(second["course_ids"], [first["course_ids"][1]])

    def test_recommendation_and_recruitment(self):
        recommended = self.chat("요가 추천해줘")
        self.assertIn("조건 비교·추천", recommended["visited_nodes"])
        self.assertIn("추천 강좌 모집 안내", recommended["visited_nodes"])
        self.assertTrue(recommended["recommendations"])
        self.assertTrue(recommended["links"])
        recruitment = self.chat("스포츠댄스 접수 기간 알려줘")
        self.assertIn("모집·신청 안내", recruitment["visited_nodes"])
        self.assertIn("날짜 계산", recruitment["called_tools"])

    def test_combined_course_information_and_notification_request_shows_course_actions(self):
        result = self.chat(
            "자양1동 스포츠댄스 초급의 접수 기간과 신청 페이지를 알려주고 알림을 등록해줘"
        )
        self.assertIn("모집·신청 안내", result["visited_nodes"])
        self.assertTrue(result["course_ids"])
        self.assertTrue(result["links"])
        self.assertIn("접수", result["answer"])

    def test_outside_and_other_district(self):
        self.assertIn("문서 밖 질문 안내", self.chat("오늘 날씨 어때?")["visited_nodes"])
        result = self.chat("강남구 요가 강좌 찾아줘")
        self.assertFalse(result["course_ids"])
        self.assertIn("근거 없음 안내", result["visited_nodes"])

    def test_chat_request_works_without_history_database(self):
        result = app.handle_screen_request(None, {
            "id": "test", "entry": {"operation": "chat", "query": "스포츠댄스 듣고싶어"}
        }, self.records)
        self.assertNotIn("error", result)
        self.assertTrue(result["course_ids"])


if __name__ == "__main__":
    unittest.main()
