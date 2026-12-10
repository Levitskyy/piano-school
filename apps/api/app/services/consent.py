from __future__ import annotations

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import UserConsent

# Версия юридических документов: при обновлении texts нужно менять и её,
# чтобы в журнале сохранялась редакция, с которой пользователь согласился.
# 2026-12-02: добавлены обработка ПДн, трансграничная передача (Resend/США)
# и точные сроки хранения.
DOCUMENT_VERSION = "2026-12-02"
REGISTRATION_DOCUMENTS = "/oferta,/privacy"
PURCHASE_DOCUMENTS = "/oferta,/privacy"
CONSENT_SOURCE = "web"


def request_metadata(request: Request) -> tuple[str | None, str | None]:
    """IP и User-Agent для журнала согласий.

    За nginx берём последний адрес из X-Forwarded-For: его подставляет
    доверенный reverse proxy. Прямой client.host используется локально.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        ip_address = forwarded.split(",")[-1].strip()[:45]
    else:
        ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return ip_address, (user_agent[:500] if user_agent else None)


def record_consent(
    session: AsyncSession,
    *,
    user_id,
    kind: str,
    documents: str,
    request: Request,
) -> UserConsent:
    """Добавляет запись о согласии в текущую транзакцию."""
    ip_address, user_agent = request_metadata(request)
    consent = UserConsent(
        user_id=user_id,
        kind=kind,
        documents=documents,
        document_version=DOCUMENT_VERSION,
        ip_address=ip_address,
        user_agent=user_agent,
        source=CONSENT_SOURCE,
    )
    session.add(consent)
    return consent
