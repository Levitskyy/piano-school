import type { Metadata } from "next";

import { ClientRedirect } from "@/components/client-redirect";
import { TeacherSlotsManager } from "@/components/teacher-slots";
import { getCurrentUser } from "@/lib/auth";
import { getIndividualLessonOffers } from "@/lib/individual-lessons";
import { getTeacherSlots } from "@/lib/teacher";

export const metadata: Metadata = {
  title: "Свободное время",
};

export default async function TeacherSlotsPage() {
  const user = await getCurrentUser();
  if (!user) return <ClientRedirect to="/login?next=/teacher-panel/slots" />;
  if (user.role === "student") return <ClientRedirect to="/account" />;

  const [slots, offers] = await Promise.all([
    getTeacherSlots(),
    getIndividualLessonOffers(),
  ]);
  const durations = Array.from(
    new Set(offers.map((offer) => offer.duration_minutes)),
  ).sort((a, b) => a - b);

  return (
    <div className="panel-page">
      <header className="panel-page-head">
        <p className="eyebrow">Преподаватель</p>
        <h1>Свободное время</h1>
        <p className="panel-lead">
          Время, которое ученики видят в расписании. Добавляйте, переносите и
          удаляйте занятия. Время указано по вашему местному времени.
        </p>
      </header>

      <TeacherSlotsManager
        slots={slots}
        timeZone={user.timezone}
        durations={durations}
      />
    </div>
  );
}
