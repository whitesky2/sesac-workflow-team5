"""방문자 정보 없이 대화별 문답을 PostgreSQL에 기록한다."""

from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

SCHEMA_FILE = Path(__file__).parent / "supabase/migrations/202612230001_chat_history.sql"
NOTIFICATION_SCHEMA_FILE = Path(__file__).parent / "supabase/migrations/202612230002_course_notifications.sql"
INSERT_TURN = """
    insert into course_chat.turns (turn_id, conversation_id, turn_number, messages)
    select %s, %s, coalesce(max(turn_number), 0) + 1, %s
    from course_chat.turns where conversation_id = %s
    having count(*) > 0 or %s = 1
    on conflict (turn_id) do nothing
"""


class ChatStoreError(Exception):
    """브라우저에 표시할 수 있는 저장 오류를 나타낸다."""


def _connect(db_url: str) -> psycopg.Connection:
    """SQLAlchemy 형식의 접속 주소도 동기 PostgreSQL 드라이버에 맞춰 연결한다."""
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
        if db_url.startswith(prefix):
            db_url = "postgresql://" + db_url.removeprefix(prefix)
            break
    return psycopg.connect(db_url, connect_timeout=6, prepare_threshold=None)


def save_turn(db_url: str, conversation_id: UUID, turn: dict) -> None:
    """질문과 답변을 한 번에 저장하고 같은 전송의 재시도는 중복 처리하지 않는다."""
    messages = [
        {"role": m["role"], "text": m["text"]}
        for m in turn["messages"]
    ]
    if not messages or any(
        m["role"] not in ("user", "assistant") or not isinstance(m["text"], str)
        for m in messages
    ):
        raise ValueError("저장할 메시지 형식을 확인해 주세요.")
    # 강좌 카드와 실행 경로는 허용한 값만 저장해 지난 채팅에서도 표시한다.
    for message, original in zip(messages, turn["messages"]):
        presentation = original.get("presentation")
        if message["role"] != "assistant" or not isinstance(presentation, dict):
            continue
        def ids(values):
            return list(dict.fromkeys(v for v in values if type(v) is int and v > 0))[:20] if isinstance(values, list) else []

        def labels(values):
            return [v[:120] for v in values if isinstance(v, str)][:30] if isinstance(values, list) else []

        course_ids = ids(presentation.get("course_ids"))
        context = presentation.get("context")
        context = context if isinstance(context, dict) else {}
        previous = ids(context.get("last_course_ids"))
        selected = context.get("selected_course_id")
        recommendations = presentation.get("recommendations", [])
        links = []
        for link in presentation.get("links", [])[:20] if isinstance(presentation.get("links"), list) else []:
            if not isinstance(link, dict) or not isinstance(link.get("url"), str) or not isinstance(link.get("label"), str):
                continue
            url = link["url"]
            try:
                parsed = urlsplit(url)
                if len(url) <= 2048 and not any(char.isspace() for char in url) and parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
                    links.append({"url": url, "label": link["label"][:200]})
            except ValueError:
                continue
        message["presentation"] = {
            "course_ids": course_ids,
            "links": links,
            "recommendations": [
                {"course_id": item["course_id"], "reason": item["reason"][:2000]}
                for item in recommendations[:20]
                if isinstance(item, dict) and item.get("course_id") in course_ids
                and isinstance(item.get("reason"), str)
            ] if isinstance(recommendations, list) else [],
            "visited_nodes": labels(presentation.get("visited_nodes")),
            "called_tools": labels(presentation.get("called_tools")),
            "context": {"last_course_ids": previous,
                        "selected_course_id": selected if type(selected) is int and selected in previous else None},
        }
    params = (UUID(turn["turnId"]), conversation_id, Jsonb(messages), conversation_id, turn["number"])
    try:
        with _connect(db_url) as connection:
            # 같은 대화를 두 탭에서 이어 써도 서버에서 순서를 하나씩 배정한다.
            connection.execute("select pg_advisory_xact_lock(%s::bigint)", (conversation_id.int >> 65,))
            try:
                with connection.transaction():
                    connection.execute(INSERT_TURN, params)
            except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
                # 첫 문답이 동시에 도착해도 테이블 초기화는 한 번에 하나씩 진행한다.
                connection.execute("select pg_advisory_xact_lock(827014229)")
                connection.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
                connection.execute(INSERT_TURN, params)
    except psycopg.errors.InsufficientPrivilege as error:
        raise ChatStoreError("대화 기록 테이블의 생성 또는 쓰기 권한을 확인해 주세요.") from error
    except psycopg.Error as error:
        raise ChatStoreError("대화 기록을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.") from error


def delete_conversation(db_url: str, conversation_id: UUID) -> None:
    """선택한 대화에 속하는 모든 문답을 한 트랜잭션으로 삭제한다."""
    try:
        with _connect(db_url) as connection:
            connection.execute("select pg_advisory_xact_lock(%s::bigint)", (conversation_id.int >> 65,))
            connection.execute(
                "delete from course_chat.turns where conversation_id = %s", (conversation_id,)
            )
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        # 첫 저장에 실패한 대화는 DB에 삭제할 문답이 없다.
        return
    except psycopg.Error as error:
        raise ChatStoreError("대화를 삭제하지 못했어요. 다시 시도해 주세요.") from error


def load_history(db_url: str) -> list[dict]:
    """대화 소유자 구분 없이 PostgreSQL에 저장된 모든 문답을 불러온다."""
    query = """
        select t.conversation_id, first.turn_id, t.turn_id, t.turn_number, t.messages
        from course_chat.turns first
        join course_chat.turns t on t.conversation_id = first.conversation_id
        where first.turn_number = 1
          and first.conversation_id is not null
        order by first.recorded_at, t.turn_number
    """
    try:
        with _connect(db_url) as connection:
            rows = connection.execute(query).fetchall()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return []
    except psycopg.Error as error:
        raise ChatStoreError("지난 채팅을 불러오지 못했어요. 다시 시도해 주세요.") from error
    return [
        {"db_id": db_id, "conversationId": str(key), "turnId": str(turn_id),
         "number": number, "messages": messages}
        for db_id, key, turn_id, number, messages in rows
    ]


def register_notification(
    db_url: str, course_number: int, course_name: str, starts_at
) -> bool:
    """강좌와 시작 시각이 같은 중복 알림은 한 번만 저장한다."""
    query = """
        insert into course_chat.notifications (course_number, course_name, starts_at)
        values (%s, %s, %s)
        on conflict (course_number, starts_at) do nothing
        returning id
    """
    try:
        with _connect(db_url) as connection:
            try:
                with connection.transaction():
                    result = connection.execute(query, (course_number, course_name, starts_at))
            except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
                connection.execute("select pg_advisory_xact_lock(827014229)")
                connection.execute(NOTIFICATION_SCHEMA_FILE.read_text(encoding="utf-8"))
                result = connection.execute(query, (course_number, course_name, starts_at))
            return result.fetchone() is not None
    except psycopg.errors.InsufficientPrivilege as error:
        raise ChatStoreError("신청 알림 테이블의 생성 또는 쓰기 권한을 확인해 주세요.") from error
    except psycopg.Error as error:
        raise ChatStoreError("신청 알림을 저장하지 못했어요. 다시 시도해 주세요.") from error


def cancel_notification(db_url: str, course_number: int, starts_at) -> bool:
    """강좌와 신청 시작 시각이 일치하는 알림 등록을 취소한다."""
    try:
        with _connect(db_url) as connection:
            result = connection.execute(
                "delete from course_chat.notifications where course_number = %s and starts_at = %s returning id",
                (course_number, starts_at),
            )
            return result.fetchone() is not None
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return False
    except psycopg.Error as error:
        raise ChatStoreError("신청 알림을 취소하지 못했어요. 다시 시도해 주세요.") from error


def load_notification_registrations(db_url: str, course_numbers: list[int]) -> list[tuple]:
    """현재 강좌 번호에 해당하는 알림의 시작 시각을 불러온다."""
    if not course_numbers:
        return []
    try:
        with _connect(db_url) as connection:
            return connection.execute(
                "select course_number, starts_at from course_chat.notifications where course_number = any(%s)",
                (course_numbers,),
            ).fetchall()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return []
    except psycopg.Error as error:
        raise ChatStoreError("신청 알림 등록 상태를 불러오지 못했어요.") from error


def take_due_notifications(db_url: str, now) -> list[dict]:
    """도래한 미표시 알림을 잠그고 표시 완료 상태로 한 번에 반환한다."""
    query = """
        with due as (
            select id from course_chat.notifications
            where starts_at <= %s and shown_at is null
            order by starts_at, id
            for update skip locked
            limit 20
        )
        update course_chat.notifications notification
        set shown_at = %s
        from due
        where notification.id = due.id
        returning notification.course_name, notification.starts_at, notification.application_url
    """
    try:
        with _connect(db_url) as connection:
            return [
                {"course_name": name, "starts_at": starts_at, "application_url": url}
                for name, starts_at, url in connection.execute(query, (now, now)).fetchall()
            ]
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return []
    except psycopg.Error as error:
        raise ChatStoreError("신청 시작 알림을 확인하지 못했어요.") from error
