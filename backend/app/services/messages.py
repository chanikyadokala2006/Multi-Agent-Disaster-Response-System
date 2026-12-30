"""Public messages: read by the triage agent, turned into a request only by an official."""
import json
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.triage import TriageAgent
from app.models.tables import Alert, PublicMessage, Recommendation, SOSRequest, User
from app.services import workflow
from app.services.geo import in_area

SENDER_EMAIL = "public-messages@demo.local"  # the owner of requests made from messages; nobody can log in as it
SAME = 0.8


def add(db: Session, channel: str, content: str, simulated: bool = False) -> PublicMessage:
    draft = TriageAgent().process(workflow.shared_state(db, message=content))
    if draft["place"] and not in_area(draft["place"]["lat"], draft["place"]["lon"]):
        draft["place"], draft["missing"] = None, ["place", *draft["missing"]]
    recent = db.scalars(select(PublicMessage).where(PublicMessage.status.in_(("NEW", "REQUEST_MADE")))
                        .order_by(PublicMessage.id.desc()).limit(100))
    draft["same_as"] = next((m.id for m in recent if SequenceMatcher(None, m.content.lower(), content.lower()).ratio() >= SAME), None)
    message = PublicMessage(channel=channel, content=content, draft=json.dumps(draft), simulated=simulated)
    db.add(message)
    db.flush()
    workflow.audit(db, "MESSAGE_READ", {"message_id": message.id, "channel": channel, "asks_for_help": draft["asks_for_help"]})
    return message


def take(db: Session, message_id: int) -> PublicMessage:
    message = db.get(PublicMessage, message_id, populate_existing=True)
    if not message:
        raise LookupError("Message not found")
    if message.status != "NEW":
        raise workflow.Conflict("This message has already been handled")
    return message


def make_request(db: Session, official: User, message_id: int, **fields) -> SOSRequest:
    with workflow.LOCK:
        message = take(db, message_id)
        sender = db.scalars(select(User).where(User.email == SENDER_EMAIL)).one()
        workflow.audit(db, "REQUEST_MADE_FROM_MESSAGE", {"message_id": message_id}, official)
        message.status = "REQUEST_MADE"
        sos = workflow.submit_sos(db, sender, **fields)  # also saves the lines above
        message.sos_request_id = sos.id
        db.commit()
    return sos


def listing(db: Session) -> list[dict]:
    """Newest first. A handled message shows the official answer, because it cannot be sent back from here yet."""
    rows = []
    for m in db.scalars(select(PublicMessage).order_by(PublicMessage.id.desc()).limit(100)):
        row = {**workflow.as_dict(m), "draft": json.loads(m.draft), "replies": []}
        if m.sos_request_id:
            row["replies"] = list(db.scalars(select(Alert.message).join(
                Recommendation, Recommendation.id == Alert.recommendation_id).where(
                Recommendation.sos_request_id == m.sos_request_id).order_by(Alert.id)))
        rows.append(row)
    return rows
