from datetime import UTC, datetime, timedelta
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.individual_lessons import (
    IndividualLessonOffer,
    LessonSlot,
    LessonSlotStatus,
)
from app.models.user import User, UserRole
from conftest import register_and_verify


class FakeYooKassa:
    def __init__(self) -> None:
        self.payments: dict[str, dict] = {}

    async def __call__(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        idempotence_key: str | None = None,
    ) -> dict:
        if method == "POST":
            payment_id = f"pay-{len(self.payments) + 1}"
            self.payments[payment_id] = {
                "amount": body["amount"],
                "metadata": body["metadata"],
            }
            return {
                "id": payment_id,
                "confirmation": {"confirmation_url": "https://yookassa.test/pay"},
            }
        return {**self.payments[path.rsplit("/", 1)[-1]], "status": "succeeded"}


async def test_teacher_views_bookings_and_sets_meeting_url(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    register_payload: dict[str, str],
    monkeypatch,
) -> None:
    now = datetime.now(UTC)
    starts_at = (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    async with session_factory() as session:
        offer = IndividualLessonOffer(
            slug="single",
            title="Разовый урок",
            lessons_count=1,
            duration_minutes=60,
            price_minor=150_000,
        )
        slot = LessonSlot(
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
            duration_minutes=60,
            status=LessonSlotStatus.FREE.value,
        )
        session.add_all([offer, slot])
        await session.commit()
        offer_id = offer.id
        slot_id = slot.id

    fake = FakeYooKassa()
    monkeypatch.setattr("app.services.payments._yookassa", fake)

    await register_and_verify(client, session_factory, register_payload)
    student_cookies = dict(client.cookies)

    purchased = await client.post(
        "/individual-lessons/purchase",
        json={
            "offer_id": str(offer_id),
            "slot_id": str(slot_id),
            "terms_accepted": True,
        },
    )
    assert purchased.status_code == 200, purchased.text
    payment_id = next(
        name
        for name, payment in fake.payments.items()
        if payment["metadata"]["order_id"] == purchased.json()["order_id"]
    )
    webhook = await client.post(
        "/payments/yookassa/webhook",
        json={"type": "notification", "object": {"id": payment_id}},
        headers={"x-forwarded-for": "185.71.76.1"},
    )
    assert webhook.status_code == 204, webhook.text

    account = await client.get("/individual-lessons/account")
    assert account.status_code == 200
    booking_id = account.json()["bookings"][0]["id"]

    teacher_payload = {
        "name": "Преподаватель",
        "email": "teacher@example.com",
        "password": "teacher-secret-123",
        "timezone": "Europe/Moscow",
        "terms_accepted": True,
    }
    assert (await client.post("/auth/register", json=teacher_payload)).status_code == 201
    async with session_factory() as session:
        teacher = await session.scalar(select(User).where(User.email == teacher_payload["email"]))
        assert teacher is not None
        teacher.role = UserRole.TEACHER.value
        await session.commit()

    login = await client.post(
        "/auth/login",
        json={
            "email": teacher_payload["email"],
            "password": teacher_payload["password"],
        },
    )
    assert login.status_code == 200
    assert login.json()["role"] == "teacher"
    teacher_cookies = dict(client.cookies)

    client.cookies.clear()
    client.cookies.update(student_cookies)
    forbidden = await client.get("/teacher/lessons")
    assert forbidden.status_code == 403

    client.cookies.clear()
    client.cookies.update(teacher_cookies)
    lessons = await client.get("/teacher/lessons")
    assert lessons.status_code == 200
    data = lessons.json()
    assert len(data) == 1
    assert data[0]["id"] == booking_id
    assert data[0]["student_email"] == register_payload["email"]
    assert data[0]["meeting_url"] is None

    updated = await client.patch(
        f"/teacher/lessons/{booking_id}",
        json={"meeting_url": "https://meet.example.com/lesson-1"},
    )
    assert updated.status_code == 200
    assert updated.json()["meeting_url"] == "https://meet.example.com/lesson-1"

    client.cookies.clear()
    client.cookies.update(student_cookies)
    account = await client.get("/individual-lessons/account")
    assert account.status_code == 200
    student_booking = account.json()["bookings"][0]
    assert student_booking["meeting_url"] == "https://meet.example.com/lesson-1"


async def _login_as_teacher(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    email: str = "teacher-slots@example.com",
) -> dict[str, str]:
    payload = {
        "name": "Преподаватель",
        "email": email,
        "password": "teacher-secret-123",
        "timezone": "Europe/Moscow",
        "terms_accepted": True,
    }
    assert (await client.post("/auth/register", json=payload)).status_code == 201
    async with session_factory() as session:
        teacher = await session.scalar(select(User).where(User.email == email))
        assert teacher is not None
        teacher.role = UserRole.TEACHER.value
        await session.commit()
    login = await client.post(
        "/auth/login",
        json={"email": email, "password": payload["password"]},
    )
    assert login.status_code == 200
    return dict(client.cookies)


async def test_teacher_creates_updates_and_deletes_free_slots(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    register_payload: dict[str, str],
) -> None:
    await register_and_verify(client, session_factory, register_payload)
    student_cookies = dict(client.cookies)
    teacher_cookies = await _login_as_teacher(client, session_factory)

    client.cookies.clear()
    client.cookies.update(student_cookies)
    assert (await client.get("/teacher/slots")).status_code == 403
    assert (
        await client.post(
            "/teacher/slots",
            json={
                "starts_at": (datetime.now(UTC) + timedelta(days=3)).isoformat(),
                "duration_minutes": 60,
            },
        )
    ).status_code == 403

    client.cookies.clear()
    client.cookies.update(teacher_cookies)

    start = (datetime.now(UTC) + timedelta(days=3)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    created = await client.post(
        "/teacher/slots",
        json={"starts_at": start.isoformat(), "duration_minutes": 60},
    )
    assert created.status_code == 201, created.text
    slot = created.json()
    assert slot["status"] == "free"
    assert datetime.fromisoformat(slot["ends_at"]) == start + timedelta(hours=1)
    assert slot["student_name"] is None

    listed = await client.get("/teacher/slots")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [slot["id"]]

    updated = await client.patch(f"/teacher/slots/{slot['id']}", json={"duration_minutes": 90})
    assert updated.status_code == 200, updated.text
    assert datetime.fromisoformat(updated.json()["ends_at"]) == start + timedelta(minutes=90)

    duplicate = await client.post(
        "/teacher/slots",
        json={"starts_at": start.isoformat(), "duration_minutes": 60},
    )
    assert duplicate.status_code == 409

    overlap = await client.post(
        "/teacher/slots",
        json={
            "starts_at": (start + timedelta(minutes=30)).isoformat(),
            "duration_minutes": 60,
        },
    )
    assert overlap.status_code == 409

    past = await client.post(
        "/teacher/slots",
        json={
            "starts_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
            "duration_minutes": 60,
        },
    )
    assert past.status_code == 422

    # Наивное время из datetime-local трактуется в часовом поясе преподавателя.
    naive = await client.post(
        "/teacher/slots",
        json={"starts_at": "2030-01-05T10:00", "duration_minutes": 30},
    )
    assert naive.status_code == 201, naive.text
    assert datetime.fromisoformat(naive.json()["starts_at"]) == datetime(
        2030, 1, 5, 7, 0, tzinfo=UTC
    )

    deleted = await client.delete(f"/teacher/slots/{slot['id']}")
    assert deleted.status_code == 204

    removed = await client.get("/teacher/slots")
    assert [item["id"] for item in removed.json()] == [naive.json()["id"]]


async def test_teacher_cannot_edit_or_delete_booked_slot(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    teacher_cookies = await _login_as_teacher(
        client, session_factory, email="teacher-booked@example.com"
    )
    client.cookies.clear()
    client.cookies.update(teacher_cookies)

    start = (datetime.now(UTC) + timedelta(days=4)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    created = await client.post(
        "/teacher/slots",
        json={"starts_at": start.isoformat(), "duration_minutes": 60},
    )
    assert created.status_code == 201, created.text
    slot_id = created.json()["id"]

    async with session_factory() as session:
        slot = await session.scalar(select(LessonSlot).where(LessonSlot.id == UUID(slot_id)))
        assert slot is not None
        slot.status = LessonSlotStatus.BOOKED.value
        await session.commit()

    updated = await client.patch(
        f"/teacher/slots/{slot_id}",
        json={"starts_at": (start + timedelta(days=1)).isoformat()},
    )
    assert updated.status_code == 409

    deleted = await client.delete(f"/teacher/slots/{slot_id}")
    assert deleted.status_code == 409


async def test_teacher_bulk_fills_day_and_skips_conflicts(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    teacher_cookies = await _login_as_teacher(
        client, session_factory, email="teacher-bulk@example.com"
    )
    client.cookies.clear()
    client.cookies.update(teacher_cookies)

    start = (datetime.now(UTC) + timedelta(days=5)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(hours=3)

    created = await client.post(
        "/teacher/slots/bulk",
        json={
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "duration_minutes": 45,
            "interval_minutes": 60,
        },
    )
    assert created.status_code == 200, created.text
    assert created.json() == {"created": 3, "skipped": 0}

    listed = await client.get("/teacher/slots")
    assert listed.status_code == 200

    def as_aware(value: str) -> datetime:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    starts = [as_aware(item["starts_at"]) for item in listed.json()]
    assert starts == [
        start,
        start + timedelta(hours=1),
        start + timedelta(hours=2),
    ]
    assert all(item["duration_minutes"] == 45 for item in listed.json())

    repeated = await client.post(
        "/teacher/slots/bulk",
        json={
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "duration_minutes": 30,
            "interval_minutes": 60,
        },
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json() == {"created": 0, "skipped": 3}

    too_short_interval = await client.post(
        "/teacher/slots/bulk",
        json={
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "duration_minutes": 60,
            "interval_minutes": 30,
        },
    )
    assert too_short_interval.status_code == 422

    reversed_window = await client.post(
        "/teacher/slots/bulk",
        json={
            "starts_at": end.isoformat(),
            "ends_at": start.isoformat(),
            "duration_minutes": 45,
            "interval_minutes": 60,
        },
    )
    assert reversed_window.status_code == 422

    too_many = await client.post(
        "/teacher/slots/bulk",
        json={
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(days=10)).isoformat(),
            "duration_minutes": 15,
            "interval_minutes": 15,
        },
    )
    assert too_many.status_code == 422
