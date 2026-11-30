"use client";

import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";

import { EmptyState } from "@/components/empty-state";
import { apiErrorMessage } from "@/lib/api-error";
import {
  formatSlotDay,
  formatSlotTime,
  formatStatusLabel,
} from "@/lib/individual-lessons-shared";
import type { TeacherLessonSlot } from "@/lib/teacher";

const FALLBACK_DURATIONS = [60];
const INTERVALS = [30, 45, 60, 75, 90, 120];

type TeacherSlotsManagerProps = {
  slots: TeacherLessonSlot[];
  timeZone: string;
  durations: number[];
};

type AddMode = "single" | "bulk";

type BulkResult = {
  created: number;
  skipped: number;
};

function toLocalInput(value: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date(value));
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((item) => item.type === type)?.value ?? "";

  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

function defaultDate(timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(Date.now() + 24 * 60 * 60 * 1000));
}

function capitalize(value: string): string {
  return value.charAt(0).toLocaleUpperCase("ru-RU") + value.slice(1);
}

function groupByDay(slots: TeacherLessonSlot[], timeZone: string) {
  const groups = new Map<string, TeacherLessonSlot[]>();
  for (const slot of slots) {
    const label = formatSlotDay(slot.starts_at, timeZone);
    const existing = groups.get(label);
    if (existing) existing.push(slot);
    else groups.set(label, [slot]);
  }
  return Array.from(groups.entries());
}

function SlotRow({
  slot,
  timeZone,
  dateLabel,
  rowSpan,
  firstOfDay,
  durationOptions,
}: {
  slot: TeacherLessonSlot;
  timeZone: string;
  dateLabel: string | null;
  rowSpan: number;
  firstOfDay: boolean;
  durationOptions: number[];
}) {
  const router = useRouter();
  const startId = useId();
  const durationId = useId();
  const [editing, setEditing] = useState(false);
  const [start, setStart] = useState(() =>
    toLocalInput(slot.starts_at, timeZone),
  );
  const [duration, setDuration] = useState(String(slot.duration_minutes));
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isFree = slot.status === "free";
  const durations = durationOptions.includes(slot.duration_minutes)
    ? durationOptions
    : [...durationOptions, slot.duration_minutes].sort((a, b) => a - b);

  async function handleSave() {
    setError(null);
    setPending(true);

    try {
      const response = await fetch(`/api/teacher/slots/${slot.id}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          starts_at: start,
          duration_minutes: Number(duration),
        }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        setError(apiErrorMessage(body));
        return;
      }
      setEditing(false);
      router.refresh();
    } catch {
      setError("Сервис временно недоступен. Попробуйте ещё раз.");
    } finally {
      setPending(false);
    }
  }

  async function handleDelete() {
    const label = formatSlotDay(slot.starts_at, timeZone);
    if (!window.confirm(`Удалить слот ${label}, ${formatSlotTime(slot.starts_at, timeZone)}?`)) {
      return;
    }

    setError(null);
    setPending(true);
    try {
      const response = await fetch(`/api/teacher/slots/${slot.id}`, {
        method: "DELETE",
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        setError(apiErrorMessage(body));
        return;
      }
      router.refresh();
    } catch {
      setError("Сервис временно недоступен. Попробуйте ещё раз.");
    } finally {
      setPending(false);
    }
  }

  const rowClassName = firstOfDay ? "slot-day-first" : undefined;
  const dateCell = dateLabel ? (
    <td className="slot-date" rowSpan={rowSpan}>
      {dateLabel}
    </td>
  ) : null;

  if (editing) {
    return (
      <tr className={rowClassName}>
        {dateCell}
        <td>
          <label className="visually-hidden" htmlFor={startId}>
            Начало
          </label>
          <input
            className="slot-inline-input"
            id={startId}
            type="datetime-local"
            required
            value={start}
            onChange={(event) => setStart(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void handleSave();
              }
            }}
          />
        </td>
        <td>
          <label className="visually-hidden" htmlFor={durationId}>
            Длительность
          </label>
          <select
            className="slot-inline-input slot-inline-duration"
            id={durationId}
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
          >
            {durations.map((value) => (
              <option key={value} value={value}>
                {value} мин
              </option>
            ))}
          </select>
        </td>
        <td>
          <span className="status-pill">{formatStatusLabel(slot.status)}</span>
        </td>
        <td>—</td>
        <td>
          <div className="slot-table-actions">
            <button
              className="button button-small"
              type="button"
              disabled={pending}
              onClick={() => void handleSave()}
            >
              {pending ? "Сохраняем…" : "Сохранить"}
            </button>
            <button
              className="button button-small button-ghost"
              type="button"
              disabled={pending}
              onClick={() => {
                setStart(toLocalInput(slot.starts_at, timeZone));
                setDuration(String(slot.duration_minutes));
                setError(null);
                setEditing(false);
              }}
            >
              Отмена
            </button>
          </div>
          {error ? (
            <p className="form-error slot-row-error" role="alert">
              {error}
            </p>
          ) : null}
        </td>
      </tr>
    );
  }

  return (
    <tr className={rowClassName}>
      {dateCell}
      <td className="slot-time">
        {formatSlotTime(slot.starts_at, timeZone)}–
        {formatSlotTime(slot.ends_at, timeZone)}
      </td>
      <td>{slot.duration_minutes} мин</td>
      <td>
        <span className="status-pill">{formatStatusLabel(slot.status)}</span>
      </td>
      <td className="slot-student">
        {slot.student_name ? (
          <>
            <span>{slot.student_name}</span>
            {slot.offer_title ? (
              <span className="slot-student-offer">{slot.offer_title}</span>
            ) : null}
          </>
        ) : (
          "—"
        )}
      </td>
      <td>
        {isFree ? (
          <div className="slot-table-actions">
            <button
              className="button button-small button-ghost"
              type="button"
              disabled={pending}
              onClick={() => setEditing(true)}
            >
              Изменить
            </button>
            <button
              className="button button-small button-ghost"
              type="button"
              disabled={pending}
              onClick={() => void handleDelete()}
            >
              {pending ? "Удаляем…" : "Удалить"}
            </button>
          </div>
        ) : (
          "—"
        )}
        {error ? (
          <p className="form-error slot-row-error" role="alert">
            {error}
          </p>
        ) : null}
      </td>
    </tr>
  );
}

export function TeacherSlotsManager({
  slots,
  timeZone,
  durations,
}: TeacherSlotsManagerProps) {
  const router = useRouter();
  const dateId = useId();
  const startId = useId();
  const endId = useId();
  const durationId = useId();
  const intervalId = useId();
  const durationOptions =
    durations.length > 0 ? durations : FALLBACK_DURATIONS;
  const defaultDuration = (preferred: number) =>
    String(
      durationOptions.includes(preferred) ? preferred : durationOptions[0],
    );
  const [mode, setMode] = useState<AddMode>("single");
  const [date, setDate] = useState(() => defaultDate(timeZone));
  const [startTime, setStartTime] = useState("10:00");
  const [endTime, setEndTime] = useState("18:00");
  const [duration, setDuration] = useState(() => defaultDuration(60));
  const [interval, setIntervalValue] = useState("60");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const isBulk = mode === "bulk";
  const intervalOptions = Array.from(
    new Set([...INTERVALS, Number(duration)]),
  )
    .filter((value) => value >= Number(duration))
    .sort((a, b) => a - b);

  function switchMode(next: AddMode) {
    const nextDuration = defaultDuration(next === "bulk" ? 45 : 60);
    setMode(next);
    setError(null);
    setNotice(null);
    setDuration(nextDuration);
    setIntervalValue(String(Math.max(Number(nextDuration), 60)));
  }

  function changeDuration(value: string) {
    setDuration(value);
    if (Number(interval) < Number(value)) setIntervalValue(value);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);

    if (isBulk && endTime <= startTime) {
      setError("Конец окна должен быть позже начала.");
      return;
    }

    setPending(true);
    try {
      if (isBulk) {
        const response = await fetch("/api/teacher/slots/bulk", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            starts_at: `${date}T${startTime}`,
            ends_at: `${date}T${endTime}`,
            duration_minutes: Number(duration),
            interval_minutes: Number(interval),
          }),
        });
        const body = (await response.json().catch(() => null)) as
          | BulkResult
          | { detail?: unknown }
          | null;
        if (!response.ok) {
          setError(apiErrorMessage(body));
          return;
        }
        const result = body as BulkResult;
        if (result.created === 0) {
          setNotice(
            `Новые слоты не созданы: всё выбранное время уже занято (${result.skipped}).`,
          );
        } else if (result.skipped > 0) {
          setNotice(
            `Готово: добавлено ${result.created}, пропущено занятых ${result.skipped}.`,
          );
        } else {
          setNotice(`Готово: добавлено ${result.created}.`);
        }
      } else {
        const response = await fetch("/api/teacher/slots", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            starts_at: `${date}T${startTime}`,
            duration_minutes: Number(duration),
          }),
        });
        const body = await response.json().catch(() => null);
        if (!response.ok) {
          setError(apiErrorMessage(body));
          return;
        }
        setNotice("Слот добавлен. Ученики увидят его в расписании.");
      }

      router.refresh();
    } catch {
      setError("Сервис временно недоступен. Попробуйте ещё раз.");
    } finally {
      setPending(false);
    }
  }

  const groups = groupByDay(slots, timeZone);

  return (
    <div className="slot-manager">
      <section className="slot-tools" aria-labelledby="slot-tools-title">
        <div className="slot-tools-head">
          <div>
            <h2 id="slot-tools-title">Добавить время</h2>
            <p className="field-hint">
              Время указывается в вашем часовом поясе ({timeZone}). Длительность
              слота: {durationOptions.join(", ")} мин — как в тарифах.
            </p>
          </div>
          <div className="slot-mode-switch" role="group" aria-label="Способ добавления">
            <button
              className={isBulk ? "button button-small button-ghost" : "button button-small"}
              type="button"
              aria-pressed={!isBulk}
              onClick={() => switchMode("single")}
            >
              Один слот
            </button>
            <button
              className={isBulk ? "button button-small" : "button button-small button-ghost"}
              type="button"
              aria-pressed={isBulk}
              onClick={() => switchMode("bulk")}
            >
              Заполнить день
            </button>
          </div>
        </div>

        <form className="slot-form" onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor={dateId}>Дата</label>
            <input
              id={dateId}
              type="date"
              required
              value={date}
              onChange={(event) => {
                setDate(event.target.value);
                setNotice(null);
              }}
            />
          </div>
          <div className="field">
            <label htmlFor={startId}>{isBulk ? "С" : "Начало"}</label>
            <input
              id={startId}
              type="time"
              required
              value={startTime}
              onChange={(event) => {
                setStartTime(event.target.value);
                setNotice(null);
              }}
            />
          </div>
          {isBulk ? (
            <div className="field">
              <label htmlFor={endId}>До</label>
              <input
                id={endId}
                type="time"
                required
                value={endTime}
                onChange={(event) => {
                  setEndTime(event.target.value);
                  setNotice(null);
                }}
              />
            </div>
          ) : null}
          <div className="field">
            <label htmlFor={durationId}>
              {isBulk ? "Урок, мин" : "Длительность, мин"}
            </label>
            <select
              id={durationId}
              value={duration}
              onChange={(event) => changeDuration(event.target.value)}
            >
              {durationOptions.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </div>
          {isBulk ? (
            <div className="field">
              <label htmlFor={intervalId}>Шаг, мин</label>
              <select
                id={intervalId}
                value={interval}
                onChange={(event) => setIntervalValue(event.target.value)}
              >
                {intervalOptions.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          <button className="button" type="submit" disabled={pending}>
            {pending
              ? "Добавляем…"
              : isBulk
                ? "Заполнить день"
                : "Добавить слот"}
          </button>
        </form>

        <p className="field-hint">
          {isBulk
            ? "Уроки встанут с выбранным шагом, пока помещаются в окно. Уже занятое время будет пропущено."
            : "Одно занятие в выбранные дату и время."}
        </p>

        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="form-notice" role="status">
            {notice}
          </p>
        ) : null}
      </section>

      <section className="account-section" aria-labelledby="slots-title">
        <div className="panel-section-head slot-section-head">
          <h2 id="slots-title">Расписание слотов</h2>
          <p className="slot-total">
            {slots.length} {slots.length === 1 ? "слот" : "слотов"} впереди
          </p>
        </div>

        {slots.length === 0 ? (
          <EmptyState
            title="Свободных слотов пока нет"
            text="Добавьте время, когда готовы провести урок, и ученики смогут записаться."
          />
        ) : (
          <div className="slot-table-wrap">
            <table className="slot-table">
              <thead>
                <tr>
                  <th scope="col">Дата</th>
                  <th scope="col">Время</th>
                  <th scope="col">Длительность</th>
                  <th scope="col">Статус</th>
                  <th scope="col">Ученик</th>
                  <th scope="col" className="slot-actions-head">
                    Действия
                  </th>
                </tr>
              </thead>
              <tbody>
                {groups.flatMap(([day, daySlots]) =>
                  daySlots.map((slot, index) => (
                    <SlotRow
                      key={`${slot.id}-${slot.starts_at}-${slot.duration_minutes}`}
                      slot={slot}
                      timeZone={timeZone}
                      dateLabel={index === 0 ? capitalize(day) : null}
                      rowSpan={daySlots.length}
                      firstOfDay={index === 0}
                      durationOptions={durationOptions}
                    />
                  )),
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
