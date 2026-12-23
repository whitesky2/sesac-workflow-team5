"""화면 요청과 강좌 검색 연결을 외부 서비스 없이 확인한다."""

import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app
import tools
from nodes import GWANGJIN_PROGRAMS_URL


class ScreenConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = tools.parse_course_file()

    def search(self, db_url, query):
        return app.handle_screen_request(
            db_url, {"id": "test", "entry": {"operation": "search_courses", "query": query}},
            self.records,
        )

    def test_local_search_without_database(self):
        result = self.search(None, "요가")
        self.assertTrue(result["course_ids"])
        self.assertTrue(result["search_notice"])
        self.assertTrue(all("요가" in row["강좌명"] for row in self.records
                            if int(row["번호"]) in result["course_ids"]))

    def test_vector_results_match_current_source_and_are_unique(self):
        number = self.records[0]["번호"]
        def document(source):
            return SimpleNamespace(metadata={"source": source, "course_number": number})
        with patch("app.search_course_documents", return_value=[
            document(tools.DEFAULT_SOURCE.name), document(tools.DEFAULT_SOURCE.name),
            document("other.txt"),
        ]):
            self.assertEqual(self.search("configured", "요가")["course_ids"], [int(number)])

    def test_search_failure_falls_back_to_file(self):
        with patch("app.search_course_documents", side_effect=RuntimeError("연결 실패")):
            self.assertTrue(self.search("configured", "요가")["course_ids"])

    def test_invalid_query_and_notification(self):
        self.assertIn("error", self.search(None, " "))
        result = app.handle_screen_request("configured", {
            "id": "test", "entry": {"operation": "register_notification", "course_id": -1}
        }, self.records)
        self.assertIn("error", result)

    def test_page_contains_date_and_course_data(self):
        page = app.build_page(self.records, "2026-12-23")
        self.assertIn('id="today-data">"2026-12-23"', page)
        self.assertNotIn('id="course-data">[]', page)

    def test_application_links_use_verified_notice_or_official_list(self):
        page = app.build_page(self.records, "2026-12-23")
        data = json.loads(re.search(r'id="course-data">(.*?)</script>', page).group(1))
        individual = next(c for c in data if c["application_label"] == "신청 안내")
        fallback = next(c for c in data if c["application_label"] == "신청처 확인")
        self.assertIn("/jachi/view.do?", individual["application_url"])
        self.assertEqual(fallback["application_url"], GWANGJIN_PROGRAMS_URL)

    def test_notification_registration_uses_selected_course(self):
        record = self.records[0]
        with patch("app.get_today_kst", SimpleNamespace(invoke=lambda _: "2026-01-01")), patch(
            "app.register_course_notification", return_value=True
        ) as register:
            result = app.handle_screen_request("configured", {
                "id": "test", "entry": {"operation": "register_notification", "course_id": int(record["번호"])}
            }, self.records)
        self.assertIn("등록했어요", result["toast"])
        self.assertEqual(register.call_args.args[1]["id"], record["번호"])

    def test_chat_authentication_error_is_actionable_and_redacted(self):
        class TypeSafeAuthenticationError(Exception):
            status_code = 401

        with patch("app.run_chat", side_effect=TypeSafeAuthenticationError("민감한 오류 내용")):
            result = app.handle_screen_request(None, {
                "id": "test", "entry": {"operation": "chat", "query": "요가"}
            }, self.records)
        self.assertIn("TIMELY_APIKEY", result["error"])
        self.assertNotIn("민감한 오류 내용", result["error"])


if __name__ == "__main__":
    unittest.main()
