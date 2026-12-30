"""Data retention (NFR-12). DESIGN GUESS: 30 days after a request is finished, its details are blurred.

The request itself stays for statistics. The note and the text of public messages are deleted, the location is rounded to about
one kilometre, and exact points are removed from the stored recommendations.
"""
import json
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.tables import AIReview, PublicMessage, Recommendation, SOSRequest, now
from app.services.workflow import audit

FINISHED = ("RESOLVED", "REJECTED", "CLOSED")


def _blur(value):
    if isinstance(value, dict):
        return {k: _blur(v) for k, v in value.items() if k not in ("path", "lat", "lon", "ai")}
    return [_blur(v) for v in value] if isinstance(value, list) else value


def anonymise_old_requests(db: Session) -> int:
    limit = now() - timedelta(days=settings.RETENTION_DAYS)
    old = list(db.scalars(select(SOSRequest).where(SOSRequest.anonymised.is_(False), SOSRequest.submitted_at < limit,
                                                   SOSRequest.status.in_(FINISHED))))
    for sos in old:
        sos.lat, sos.lon, sos.note, sos.anonymised = round(sos.lat, 2), round(sos.lon, 2), "", True
        db.execute(delete(AIReview).where(AIReview.sos_request_id == sos.id))
        for rec in db.scalars(select(Recommendation).where(Recommendation.sos_request_id == sos.id)):
            rec.content = json.dumps(_blur(json.loads(rec.content)))
    for message in db.scalars(select(PublicMessage).where(PublicMessage.status != "NEW", PublicMessage.content != "",
                                                          PublicMessage.created_at < limit)):
        message.content, message.draft = "", json.dumps(_blur(json.loads(message.draft) | {"summary": "", "place": None, "place_words": ""}))
        db.execute(delete(AIReview).where(AIReview.message_id == message.id))
    if old:
        audit(db, "OLD_REQUESTS_ANONYMISED", {"sos_request_ids": [s.id for s in old]})
    db.commit()
    return len(old)
