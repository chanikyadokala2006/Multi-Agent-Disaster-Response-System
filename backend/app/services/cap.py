"""Public alerts in the Common Alerting Protocol 1.2, the format that phone networks and broadcasters read.

This prototype never sends the file. It is marked "Exercise" for test data and "Test" otherwise, so nobody
can take it for a real warning by accident. Spec: https://docs.oasis-open.org/emergency/cap/v1.2/
"""
import json
import xml.etree.ElementTree as ET
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models.tables import Alert, Disaster, Recommendation
from app.services.workflow import Conflict, in_utc

NAMESPACE = "urn:oasis:names:tc:emergency:cap:1.2"
CATEGORY = {"FLOOD": "Met", "CYCLONE": "Met", "EARTHQUAKE": "Geo", "WILDFIRE": "Fire"}
SEVERITY = {"CRITICAL": "Extreme", "HIGH": "Severe", "MEDIUM": "Moderate", "LOW": "Minor"}


def to_xml(db: Session, alert_id: int) -> str:
    alert = db.get(Alert, alert_id)
    if not alert:
        raise LookupError("Alert not found")
    rec = db.get(Recommendation, alert.recommendation_id)
    disaster = rec.disaster_id and db.get(Disaster, rec.disaster_id)
    if alert.recipient_user_id or not disaster:
        raise Conflict("Only a public disaster alert can be exported")
    plan, sent = json.loads(rec.content), in_utc(alert.issued_at).replace(microsecond=0)
    lat, lon, radius = plan.get("area") or (disaster.lat, disaster.lon, disaster.radius_km)
    root = ET.Element("alert", xmlns=NAMESPACE)

    def add(parent, **fields):
        for name, value in fields.items():
            ET.SubElement(parent, name).text = str(value)
    def moment(value):
        return value.isoformat().replace("+00:00", "-00:00")  # the standard writes UTC this way
    add(root, identifier=f"disaster-prototype-{alert.id}", sender="disaster-prototype.local", sent=moment(sent),
        status="Exercise" if disaster.simulated else "Test", msgType="Alert", scope="Public")
    info = ET.SubElement(root, "info")
    add(info, language="en-IN", category=CATEGORY[disaster.type], event=disaster.type.capitalize(),
        urgency="Immediate" if plan["severity"] in ("HIGH", "CRITICAL") else "Expected", severity=SEVERITY[plan["severity"]],
        certainty="Observed", expires=moment(sent + timedelta(hours=24)), senderName="Disaster response prototype",
        headline=f"{disaster.type.capitalize()} alert, {plan['severity'].lower()} severity", description=alert.message)
    area = ET.SubElement(info, "area")
    add(area, areaDesc=f"{radius} km around {lat:.4f}, {lon:.4f}", circle=f"{lat},{lon} {radius}")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
