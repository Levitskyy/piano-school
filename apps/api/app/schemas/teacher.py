from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.constants import LESSON_DURATION_MINUTES


class TeacherLessonBookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_id: UUID
    student_name: str
    student_email: str
    offer_title: str
    status: str
    starts_at: datetime
    ends_at: datetime
    meeting_url: str | None
    created_at: datetime


class TeacherLessonUpdateIn(BaseModel):
    meeting_url: HttpUrl | None


class TeacherLessonSlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    status: str
    student_name: str | None = None
    offer_title: str | None = None


class TeacherLessonSlotIn(BaseModel):
    # Наивное время (datetime-local) трактуется в часовом поясе преподавателя.
    starts_at: datetime
    duration_minutes: int = Field(default=LESSON_DURATION_MINUTES, ge=15, le=240)


class TeacherLessonSlotUpdateIn(BaseModel):
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=240)


class TeacherLessonSlotsBulkIn(BaseModel):
    # Наивные границы окна трактуются в часовом поясе преподавателя.
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int = Field(default=LESSON_DURATION_MINUTES, ge=15, le=240)
    interval_minutes: int = Field(default=60, ge=15, le=1440)


class TeacherLessonSlotsBulkOut(BaseModel):
    created: int
    skipped: int
