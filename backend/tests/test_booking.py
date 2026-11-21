"""Scheduling: slots, safe booking under concurrency, reschedule, cancel, reminders."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app
from tests import samples
from tests.test_api import create_job, ranked, upload


def setup_two_invited(client):
    """A job with two scored candidates, both invited to the same interview type."""
    job = create_job(client)
    upload(client, job["id"], [("a.docx", samples.docx_bytes(samples.STRONG_CV)), ("b.pdf", samples.pdf_bytes(samples.WEAK_CV))])
    itype = client.post(
        "/interview-types",
        json={
            "name": "Screening call",
            "duration_min": 30,
            "buffer_min": 15,
            "interviewer_ids": [client.user["id"]],
            "working_hours": {"days": [0, 1, 2, 3, 4, 5, 6], "start": "09:00", "end": "17:00"},
        },
    )
    assert itype.status_code == 200, itype.text
    tokens = []
    for row in ranked(client, job["id"])["items"]:
        r = client.post(f"/applications/{row['id']}/invite", json={"interview_type_id": itype.json()["id"]})
        assert r.status_code == 200, r.text
        tokens.append(r.json()["booking_url"].rsplit("/", 1)[-1])
    return job, tokens


def test_invite_book_and_slot_disappears_for_others(client, outbox):
    job, (t1, t2) = setup_two_invited(client)
    public = TestClient(app)
    assert [m["subject"] for m in outbox][:2] == ["Interview invitation: Senior Python Developer at Acme"] * 2
    assert all(r["stage"] == "shortlisted" for r in ranked(client, job["id"])["items"])

    page = public.get(f"/book/{t1}").json()
    assert page["interview"] == {"name": "Screening call", "duration_min": 30} and page["booked"] is None
    slots = page["slots"]
    assert len(slots) > 20
    first = datetime.fromisoformat(slots[0])
    assert first >= datetime.now(timezone.utc) + timedelta(hours=2)  # minimum notice

    outbox.clear()
    r = public.post(f"/book/{t1}", json={"start": slots[0], "timezone": "Asia/Karachi"})
    assert r.status_code == 200, r.text
    assert r.json()["booked"]["meet_link"].startswith("https://meet.example.com/fake-")
    confirmation = next(m for m in outbox if m["subject"].startswith("Confirmed"))
    assert confirmation["to"] == "ayesha.khan@example.com" and confirmation["attachments"] == ["interview.ics"]
    assert "(Asia/Karachi)" in confirmation["body"]
    assert any(m["subject"].startswith("Interview booked") and m["to"] == client.email for m in outbox)

    # the slot, and the ones inside its 15-minute buffer, are gone for the second candidate
    other = public.get(f"/book/{t2}").json()["slots"]
    assert slots[0] not in other and slots[1] not in other
    assert public.post(f"/book/{t2}", json={"start": slots[0]}).status_code == 409
    assert public.post(f"/book/{t1}", json={"start": slots[5]}).status_code == 409  # already booked: must reschedule

    listing = client.get("/interviews").json()
    assert len(listing["interviews"]) == 1 and listing["interviews"][0]["candidate"] == "Ayesha Khan"
    assert [p["candidate"] for p in listing["pending"]] == ["Bilal Ahmed"]
    stages = {r["candidate"]["name"]: r["stage"] for r in ranked(client, job["id"])["items"]}
    assert stages == {"Ayesha Khan": "interview", "Bilal Ahmed": "shortlisted"}


def test_two_candidates_racing_for_one_slot_exactly_one_wins(client):
    _, (t1, t2) = setup_two_invited(client)
    slot = TestClient(app).get(f"/book/{t1}").json()["slots"][3]

    def attempt(token):
        return TestClient(app).post(f"/book/{token}", json={"start": slot}).status_code

    for _ in range(1):
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(attempt, [t1, t2]))
    assert codes == [200, 409]
    assert len(client.get("/interviews").json()["interviews"]) == 1


def test_reschedule_frees_old_slot_and_cancel_reopens_link(client, outbox):
    _, (t1, t2) = setup_two_invited(client)
    public = TestClient(app)
    slots = public.get(f"/book/{t1}").json()["slots"]
    assert public.post(f"/book/{t1}", json={"start": slots[0]}).status_code == 200

    # moving to a taken or bogus time fails and keeps the original booking
    bogus = (datetime.fromisoformat(slots[0]) + timedelta(minutes=7)).isoformat()
    assert public.post(f"/book/{t1}/reschedule", json={"action": "reschedule", "start": bogus}).status_code == 409
    assert public.get(f"/book/{t1}").json()["booked"]["start_at"] == slots[0]

    r = public.post(f"/book/{t1}/reschedule", json={"action": "reschedule", "start": slots[10]})
    assert r.status_code == 200 and r.json()["booked"]["start_at"] == slots[10]
    assert slots[0] in public.get(f"/book/{t2}").json()["slots"]  # old slot is free again
    assert slots[10] not in public.get(f"/book/{t2}").json()["slots"]
    assert [i["status"] for i in client.get("/interviews").json()["interviews"]] == ["cancelled", "booked"] or \
        sorted(i["status"] for i in client.get("/interviews").json()["interviews"]) == ["booked", "cancelled"]

    outbox.clear()
    assert public.post(f"/book/{t1}/reschedule", json={"action": "cancel"}).json() == {"ok": True, "booked": None}
    assert any(m["subject"].startswith("Cancelled") for m in outbox)
    page = public.get(f"/book/{t1}").json()
    assert page["booked"] is None and page["expired"] is False and slots[10] in page["slots"]
    assert public.post(f"/book/{t1}/reschedule", json={"action": "cancel"}).status_code == 409


def test_expired_and_invalid_links(client, db):
    from app.models import BookingLink

    _, (t1, _) = setup_two_invited(client)
    public = TestClient(app)
    assert public.get("/book/not-a-real-token").status_code == 404
    slot = public.get(f"/book/{t1}").json()["slots"][0]
    link = db.query(BookingLink).filter(BookingLink.token == t1).one()
    link.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    page = public.get(f"/book/{t1}").json()
    assert page["expired"] is True and page["slots"] == []
    assert public.post(f"/book/{t1}", json={"start": slot}).status_code == 410


def test_reminders_and_no_show_followups(client, db, outbox):
    from app.models import BookingLink, Interview
    from app.workers import tasks

    _, (t1, t2) = setup_two_invited(client)
    public = TestClient(app)
    slot = public.get(f"/book/{t1}").json()["slots"][0]
    public.post(f"/book/{t1}", json={"start": slot})
    booked = db.query(BookingLink).filter(BookingLink.token == t1).one()
    iv = db.get(Interview, booked.interview_id)

    outbox.clear()
    iv.start_at = datetime.now(timezone.utc) + timedelta(hours=20)
    db.commit()
    tasks.send_reminders()
    tasks.send_reminders()  # idempotent: each reminder goes out once
    assert [m["subject"] for m in outbox if m["to"] == "ayesha.khan@example.com"] == [
        "Reminder: your interview for Senior Python Developer is tomorrow"
    ]
    db.refresh(iv)
    iv.start_at = datetime.now(timezone.utc) + timedelta(minutes=50)
    db.commit()
    tasks.send_reminders()
    tasks.send_reminders()
    assert sum(m["subject"].startswith("Starting soon") for m in outbox) == 1

    # the other candidate never booked: nudge at 48 hours, recruiter alert at 96
    outbox.clear()
    pending = db.query(BookingLink).filter(BookingLink.token == t2).one()
    pending.created_at = datetime.now(timezone.utc) - timedelta(hours=50)
    db.commit()
    tasks.booking_followups()
    tasks.booking_followups()
    assert [m["to"] for m in outbox if m["subject"].startswith("Still interested")] == ["bilal@example.com"]
    db.refresh(pending)
    pending.created_at = datetime.now(timezone.utc) - timedelta(hours=100)
    db.commit()
    tasks.booking_followups()
    tasks.booking_followups()
    assert [m["to"] for m in outbox if m["subject"].startswith("No booking after 4 days")] == [client.email]


def test_rejecting_cancels_the_interview_and_delayed_rejection_email(client, db, outbox):
    from app.models import Application
    from app.workers import tasks

    job, (t1, _) = setup_two_invited(client)
    public = TestClient(app)
    public.post(f"/book/{t1}", json={"start": public.get(f"/book/{t1}").json()["slots"][0]})
    row = next(r for r in ranked(client, job["id"])["items"] if r["stage"] == "interview")
    client.put("/settings", json={"rejection_email_enabled": True, "rejection_email_delay_hours": 48})

    outbox.clear()
    client.patch(f"/applications/{row['id']}", json={"stage": "rejected"})
    assert [i["status"] for i in client.get("/interviews").json()["interviews"]] == ["cancelled"]
    tasks.send_rejection_emails()
    assert not any("Your application" in m["subject"] for m in outbox)  # delayed, not instant

    a = db.get(Application, row["id"])
    a.rejected_at = datetime.now(timezone.utc) - timedelta(hours=49)
    db.commit()
    tasks.send_rejection_emails()
    tasks.send_rejection_emails()
    assert sum("Your application" in m["subject"] for m in outbox) == 1
