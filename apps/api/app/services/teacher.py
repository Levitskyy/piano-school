from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import HttpUrl
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.individual_lessons import (
    LessonBooking,
    LessonBookingStatus,
    LessonPackage,
    LessonSlot,
    LessonSlotStatus,
)
from app.models.user import User
from app.schemas.teacher import (
    TeacherLessonBookingOut,
    TeacherLessonSlotOut,
    TeacherLessonSlotsBulkOut,
)
from app.services import individual_lessons as individual_lessons_service

MAX_BULK_SLOTS = 200


class SlotNotFoundError(Exception):
    pass


class SlotConflictError(Exception):
    pass


class SlotNotEditableError(Exception):
    pass


class SlotValidationError(Exception):
    pass


def booking_out(booking: LessonBooking) -> TeacherLessonBookingOut:
    return TeacherLessonBookingOut(
        id=booking.id,
        student_id=booking.user_id,
        student_name=booking.user.name,
        student_email=booking.user.email,
        offer_title=booking.package.offer.title,
        status=booking.status,
        starts_at=booking.slot.starts_at,
        ends_at=booking.slot.ends_at,
        meeting_url=booking.meeting_url,
        created_at=booking.created_at,
    )


def booking_query():
    return (
        select(LessonBooking)
        .join(LessonSlot, LessonBooking.slot_id == LessonSlot.id)
        .options(
            selectinload(LessonBooking.user),
            selectinload(LessonBooking.package).selectinload(LessonPackage.offer),
            selectinload(LessonBooking.slot),
        )
        .order_by(LessonSlot.starts_at)
    )


async def list_bookings(session: AsyncSession) -> list[TeacherLessonBookingOut]:
    result = await session.scalars(booking_query())
    return [booking_out(booking) for booking in result.all()]


async def update_meeting_url(
    session: AsyncSession,
    booking_id: UUID,
    meeting_url: HttpUrl | None,
) -> TeacherLessonBookingOut:
    booking = await session.scalar(booking_query().where(LessonBooking.id == booking_id))
    if booking is None:
        raise LookupError("Запись не найдена")

    booking.meeting_url = str(meeting_url) if meeting_url else None
    await session.commit()
    return booking_out(booking)


async def _reload_booking(session: AsyncSession, booking_id: UUID) -> TeacherLessonBookingOut:
    booking = await session.scalar(booking_query().where(LessonBooking.id == booking_id))
    if booking is None:
        raise LookupError("Запись не найдена")
    return booking_out(booking)


async def cancel_booking(session: AsyncSession, booking_id: UUID) -> TeacherLessonBookingOut:
    try:
        await individual_lessons_service.cancel_booking(session, booking_id, allow_late=True)
    except individual_lessons_service.BookingNotFoundError as exc:
        raise LookupError(str(exc)) from exc
    return await _reload_booking(session, booking_id)


def _slot_out(slot: LessonSlot, booking: LessonBooking | None = None) -> TeacherLessonSlotOut:
    return TeacherLessonSlotOut(
        id=slot.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        duration_minutes=slot.duration_minutes,
        status=slot.status,
        student_name=booking.user.name if booking is not None else None,
        offer_title=(booking.package.offer.title if booking is not None else None),
    )


def _confirmed_booking_query():
    return select(LessonBooking).where(LessonBooking.status == LessonBookingStatus.CONFIRMED.value)


def _slot_booking_options():
    return (
        selectinload(LessonBooking.user),
        selectinload(LessonBooking.package).selectinload(LessonPackage.offer),
    )


async def _get_slot(
    session: AsyncSession, slot_id: UUID, *, for_update: bool = False
) -> LessonSlot:
    query = select(LessonSlot).where(LessonSlot.id == slot_id)
    if for_update:
        query = query.with_for_update()
    slot = await session.scalar(query)
    if slot is None:
        raise SlotNotFoundError("Время занятия не найдено")
    return slot


async def _get_confirmed_booking(session: AsyncSession, slot_id: UUID) -> LessonBooking | None:
    return await session.scalar(
        _confirmed_booking_query()
        .where(LessonBooking.slot_id == slot_id)
        .options(*_slot_booking_options())
    )


def _resolve_local(user: User, value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=individual_lessons_service.user_timezone(user))
    return value.astimezone(UTC)


def _resolve_starts_at(user: User, value: datetime) -> datetime:
    starts_at = _resolve_local(user, value)
    if starts_at <= datetime.now(UTC):
        raise SlotValidationError("Время занятия должно быть в будущем")
    return starts_at


async def _ensure_no_overlap(
    session: AsyncSession,
    starts_at: datetime,
    ends_at: datetime,
    *,
    exclude_slot_id: UUID | None = None,
) -> None:
    query = select(LessonSlot.id).where(
        LessonSlot.starts_at < ends_at,
        LessonSlot.ends_at > starts_at,
    )
    if exclude_slot_id is not None:
        query = query.where(LessonSlot.id != exclude_slot_id)
    if await session.scalar(query.limit(1)) is not None:
        raise SlotConflictError("Это время пересекается с другим занятием")


async def list_slots(session: AsyncSession) -> list[TeacherLessonSlotOut]:
    slots = list(
        await session.scalars(
            select(LessonSlot)
            .where(LessonSlot.starts_at > datetime.now(UTC))
            .order_by(LessonSlot.starts_at)
        )
    )
    if not slots:
        return []

    bookings = await session.scalars(
        _confirmed_booking_query()
        .where(LessonBooking.slot_id.in_([slot.id for slot in slots]))
        .options(*_slot_booking_options())
    )
    bookings_by_slot = {booking.slot_id: booking for booking in bookings.all()}
    return [_slot_out(slot, bookings_by_slot.get(slot.id)) for slot in slots]


async def create_slot(
    session: AsyncSession,
    user: User,
    starts_at: datetime,
    duration_minutes: int,
) -> TeacherLessonSlotOut:
    start = _resolve_starts_at(user, starts_at)
    end = start + timedelta(minutes=duration_minutes)
    await _ensure_no_overlap(session, start, end)

    slot = LessonSlot(
        starts_at=start,
        ends_at=end,
        duration_minutes=duration_minutes,
        status=LessonSlotStatus.FREE.value,
    )
    session.add(slot)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise SlotConflictError("Это время уже занято") from exc

    return _slot_out(await _get_slot(session, slot.id))


async def create_slots_bulk(
    session: AsyncSession,
    user: User,
    starts_at: datetime,
    ends_at: datetime,
    duration_minutes: int,
    interval_minutes: int,
) -> TeacherLessonSlotsBulkOut:
    start = _resolve_starts_at(user, starts_at)
    end = _resolve_local(user, ends_at)
    if end <= start:
        raise SlotValidationError("Окончание окна должно быть позже начала")
    if interval_minutes < duration_minutes:
        raise SlotValidationError("Интервал между уроками не может быть меньше длительности урока")

    duration = timedelta(minutes=duration_minutes)
    candidates: list[datetime] = []
    cursor = start
    while cursor + duration <= end:
        if len(candidates) >= MAX_BULK_SLOTS:
            raise SlotValidationError(
                f"За один раз можно добавить не более {MAX_BULK_SLOTS} занятий"
            )
        candidates.append(cursor)
        cursor += timedelta(minutes=interval_minutes)
    if not candidates:
        raise SlotValidationError("В указанном окне не помещается ни один урок")

    last_end = candidates[-1] + duration
    existing = await session.scalars(
        select(LessonSlot).where(
            LessonSlot.starts_at < last_end,
            LessonSlot.ends_at > start,
        )
    )
    intervals = [
        (
            individual_lessons_service.as_utc(slot.starts_at),
            individual_lessons_service.as_utc(slot.ends_at),
        )
        for slot in existing.all()
    ]

    created = 0
    skipped = 0
    for candidate in candidates:
        candidate_end = candidate + duration
        if any(
            candidate < existing_end and candidate_end > existing_start
            for existing_start, existing_end in intervals
        ):
            skipped += 1
            continue

        session.add(
            LessonSlot(
                starts_at=candidate,
                ends_at=candidate_end,
                duration_minutes=duration_minutes,
                status=LessonSlotStatus.FREE.value,
            )
        )
        intervals.append((candidate, candidate_end))
        created += 1

    if created:
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise SlotConflictError(
                "Не удалось добавить занятия: часть времени уже занята. "
                "Обновите страницу и попробуйте снова."
            ) from exc

    return TeacherLessonSlotsBulkOut(created=created, skipped=skipped)


async def update_slot(
    session: AsyncSession,
    user: User,
    slot_id: UUID,
    *,
    starts_at: datetime | None = None,
    duration_minutes: int | None = None,
) -> TeacherLessonSlotOut:
    slot = await _get_slot(session, slot_id, for_update=True)
    if slot.status != LessonSlotStatus.FREE.value:
        raise SlotNotEditableError("Занятое время нельзя изменить. Сначала отмените запись.")

    if starts_at is not None:
        start = _resolve_starts_at(user, starts_at)
    else:
        start = individual_lessons_service.as_utc(slot.starts_at)
    duration = duration_minutes if duration_minutes is not None else slot.duration_minutes
    end = start + timedelta(minutes=duration)
    await _ensure_no_overlap(session, start, end, exclude_slot_id=slot.id)

    slot.starts_at = start
    slot.ends_at = end
    slot.duration_minutes = duration
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise SlotConflictError("Это время уже занято") from exc

    return _slot_out(await _get_slot(session, slot_id))


async def delete_slot(session: AsyncSession, slot_id: UUID) -> None:
    slot = await _get_slot(session, slot_id, for_update=True)
    if slot.status != LessonSlotStatus.FREE.value:
        raise SlotNotEditableError("Занятое время нельзя удалить. Сначала отмените запись.")
    has_booking = await session.scalar(
        select(LessonBooking.id).where(LessonBooking.slot_id == slot_id).limit(1)
    )
    if has_booking is not None:
        raise SlotNotEditableError(
            "С этим временем связана история записей. Измените время или оставьте его в расписании."
        )

    await session.delete(slot)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise SlotNotEditableError(
            "Это время используется в записях и не может быть удалено"
        ) from exc
