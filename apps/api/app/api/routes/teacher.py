from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db import get_session
from app.models.user import User, UserRole
from app.schemas.teacher import (
    TeacherLessonBookingOut,
    TeacherLessonSlotIn,
    TeacherLessonSlotOut,
    TeacherLessonSlotsBulkIn,
    TeacherLessonSlotsBulkOut,
    TeacherLessonSlotUpdateIn,
    TeacherLessonUpdateIn,
)
from app.services import individual_lessons as individual_lessons_service
from app.services import payments as payments_service
from app.services import teacher as teacher_service

router = APIRouter(prefix="/teacher", tags=["teacher"])

TEACHER_ROLES = (UserRole.TEACHER, UserRole.ADMIN)
UNPROCESSABLE = status.HTTP_422_UNPROCESSABLE_CONTENT


def _slot_http_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (teacher_service.SlotConflictError, teacher_service.SlotNotEditableError),
    ):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, teacher_service.SlotValidationError):
        return HTTPException(status_code=UNPROCESSABLE, detail=str(exc))
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/slots", response_model=list[TeacherLessonSlotOut])
async def list_slots(
    _: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[TeacherLessonSlotOut]:
    await payments_service.release_expired_orders(session)
    return await teacher_service.list_slots(session)


@router.post(
    "/slots",
    response_model=TeacherLessonSlotOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_slot(
    payload: TeacherLessonSlotIn,
    user: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TeacherLessonSlotOut:
    try:
        return await teacher_service.create_slot(
            session, user, payload.starts_at, payload.duration_minutes
        )
    except (
        teacher_service.SlotValidationError,
        teacher_service.SlotConflictError,
    ) as exc:
        raise _slot_http_error(exc) from exc


@router.post("/slots/bulk", response_model=TeacherLessonSlotsBulkOut)
async def create_slots_bulk(
    payload: TeacherLessonSlotsBulkIn,
    user: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TeacherLessonSlotsBulkOut:
    try:
        return await teacher_service.create_slots_bulk(
            session,
            user,
            payload.starts_at,
            payload.ends_at,
            payload.duration_minutes,
            payload.interval_minutes,
        )
    except (
        teacher_service.SlotValidationError,
        teacher_service.SlotConflictError,
    ) as exc:
        raise _slot_http_error(exc) from exc


@router.patch("/slots/{slot_id}", response_model=TeacherLessonSlotOut)
async def update_slot(
    slot_id: UUID,
    payload: TeacherLessonSlotUpdateIn,
    user: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TeacherLessonSlotOut:
    try:
        return await teacher_service.update_slot(
            session,
            user,
            slot_id,
            starts_at=payload.starts_at,
            duration_minutes=payload.duration_minutes,
        )
    except (
        teacher_service.SlotNotFoundError,
        teacher_service.SlotValidationError,
        teacher_service.SlotConflictError,
        teacher_service.SlotNotEditableError,
    ) as exc:
        raise _slot_http_error(exc) from exc


@router.delete("/slots/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_slot(
    slot_id: UUID,
    _: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await teacher_service.delete_slot(session, slot_id)
    except (
        teacher_service.SlotNotFoundError,
        teacher_service.SlotNotEditableError,
    ) as exc:
        raise _slot_http_error(exc) from exc


@router.get("/lessons", response_model=list[TeacherLessonBookingOut])
async def list_lessons(
    _: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[TeacherLessonBookingOut]:
    return await teacher_service.list_bookings(session)


@router.patch("/lessons/{booking_id}", response_model=TeacherLessonBookingOut)
async def update_lesson(
    booking_id: UUID,
    payload: TeacherLessonUpdateIn,
    _: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TeacherLessonBookingOut:
    try:
        return await teacher_service.update_meeting_url(session, booking_id, payload.meeting_url)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/lessons/{booking_id}/cancel", response_model=TeacherLessonBookingOut)
async def cancel_lesson(
    booking_id: UUID,
    _: User = Depends(require_roles(*TEACHER_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TeacherLessonBookingOut:
    try:
        return await teacher_service.cancel_booking(session, booking_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (
        individual_lessons_service.BookingUnavailableError,
        individual_lessons_service.SlotUnavailableError,
    ) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
