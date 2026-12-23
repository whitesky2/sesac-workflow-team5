"""알림 등록과 취소가 다시 연 화면의 상태에 반영되는지 확인한다."""

import unittest
from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import app
from course_app.notifications import KST, course_notification_start


class NotificationConnection:
    """알림 쿼리의 입력과 결과를 메모리에서 확인한다."""

    def __init__(self):
        self.rows = set()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return nullcontext()

    def execute(self, query, params):
        query = query.strip().lower()
        if query.startswith("insert"):
            key = (params[0], params[2])
            result = None if key in self.rows else ("등록 번호",)
            self.rows.add(key)
        elif query.startswith("delete"):
            result = ("등록 번호",) if params in self.rows else None
            self.rows.discard(params)
        elif query.startswith("select"):
            rows = [(number, start) for number, start in self.rows if number in params[0]]
            return SimpleNamespace(fetchall=lambda: rows)
        else:
            raise AssertionError(query)
        return SimpleNamespace(fetchone=lambda: result)


class CourseNotificationTests(unittest.TestCase):
    def setUp(self):
        self.connection = NotificationConnection()
        self.records = [{"번호": "1", "강좌명": "요가", "접수기간": "2026-12-24~2026-12-31"}]
        self.connect = patch("chat_store._connect", return_value=self.connection)
        self.connect.start()
        self.addCleanup(self.connect.stop)
        self.today = patch("app.get_today_kst", SimpleNamespace(invoke=lambda _: "2026-12-23"))
        self.today.start()
        self.addCleanup(self.today.stop)

    def request(self, operation):
        return app.handle_screen_request("configured", {
            "id": "test", "entry": {"operation": operation, "course_id": 1}
        }, self.records)

    def test_cancel_is_persisted_and_can_be_registered_again(self):
        self.assertEqual(self.request("notification_status")["registered_ids"], [])
        self.assertIn("등록했어요", self.request("register_notification")["toast"])
        self.assertEqual(self.request("notification_status")["registered_ids"], [1])
        self.assertIn("취소했어요", self.request("cancel_notification")["toast"])
        self.assertEqual(self.request("notification_status")["registered_ids"], [])
        self.assertIn("등록했어요", self.request("register_notification")["toast"])

    def test_cancel_preserves_other_start_dates(self):
        other = datetime(2027, 3, 1, 9, tzinfo=KST)
        self.connection.rows.add((1, other))
        self.request("register_notification")
        self.request("cancel_notification")
        self.assertEqual(self.connection.rows, {(1, other)})
        self.assertEqual(self.request("notification_status")["registered_ids"], [])

    def test_start_uses_korean_time(self):
        start = course_notification_start({"enrol": "2026-12-24~2026-12-31"})
        self.assertEqual(start, datetime(2026, 12, 24, 9, tzinfo=KST))


if __name__ == "__main__":
    unittest.main()
