"""Calendar providers: free/busy lookup and event creation.

`FakeCalendar` is used until Google OAuth credentials are configured. It keeps
no state of its own: ScreenWise's own bookings are always checked from the
database, so slot locking works the same with either provider.
"""

import time
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_API = "https://www.googleapis.com/calendar/v3"
GOOGLE_SCOPES = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.freebusy"

Interval = tuple[datetime, datetime]


class CalendarError(RuntimeError):
    pass


class FakeCalendar:
    name = "fake"

    def busy(self, db: Session, user: User, start: datetime, end: datetime) -> list[Interval]:
        return []

    def create_event(self, db, organizer, attendees, start, end, summary, description) -> tuple[str, str]:
        event_id = f"fake-{uuid.uuid4().hex[:12]}"
        # Deliberately not a real Meet URL, so nobody mistakes a dev booking for a live meeting.
        return event_id, f"https://meet.example.com/{event_id}"

    def delete_event(self, db, organizer, event_id: str) -> None:
        return None


class GoogleCalendar:
    name = "google"

    def _token(self, db: Session, user: User) -> str | None:
        tokens = user.google_tokens
        if not tokens or not tokens.get("refresh_token"):
            return None
        if tokens.get("access_token") and tokens.get("expires_at", 0) > time.time() + 60:
            return tokens["access_token"]
        resp = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "refresh_token": tokens["refresh_token"],
                "grant_type": "refresh_token",
            },
            timeout=15,
        )
        if resp.status_code != 200:
            raise CalendarError(f"Google token refresh failed for {user.email}")
        data = resp.json()
        user.google_tokens = {
            **tokens,
            "access_token": data["access_token"],
            "expires_at": time.time() + data.get("expires_in", 3600),
        }
        db.flush()
        return data["access_token"]

    def busy(self, db: Session, user: User, start: datetime, end: datetime) -> list[Interval]:
        token = self._token(db, user)
        if not token:
            return []  # calendar not connected: only ScreenWise's own bookings apply
        resp = httpx.post(
            f"{GOOGLE_API}/freeBusy",
            headers={"Authorization": f"Bearer {token}"},
            json={"timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": "primary"}]},
            timeout=15,
        )
        if resp.status_code != 200:
            raise CalendarError("Could not read the interviewer's calendar")
        periods = resp.json().get("calendars", {}).get("primary", {}).get("busy", [])
        return [
            (datetime.fromisoformat(p["start"].replace("Z", "+00:00")), datetime.fromisoformat(p["end"].replace("Z", "+00:00")))
            for p in periods
        ]

    def create_event(self, db, organizer, attendees, start, end, summary, description) -> tuple[str | None, str | None]:
        token = self._token(db, organizer) if organizer else None
        if not token:
            return None, None  # nobody on the panel has connected a calendar yet
        resp = httpx.post(
            f"{GOOGLE_API}/calendars/primary/events",
            params={"conferenceDataVersion": 1, "sendUpdates": "all"},
            headers={"Authorization": f"Bearer {token}"},
            json={
                "summary": summary,
                "description": description,
                "start": {"dateTime": start.astimezone(timezone.utc).isoformat()},
                "end": {"dateTime": end.astimezone(timezone.utc).isoformat()},
                "attendees": [{"email": e} for e in attendees if e],
                "conferenceData": {
                    "createRequest": {
                        "requestId": uuid.uuid4().hex,
                        "conferenceSolutionKey": {"type": "hangoutsMeet"},
                    }
                },
            },
            timeout=20,
        )
        if resp.status_code not in (200, 201):
            raise CalendarError("Google Calendar rejected the event")
        data = resp.json()
        return data.get("id"), data.get("hangoutLink")

    def delete_event(self, db, organizer, event_id: str) -> None:
        token = self._token(db, organizer) if organizer else None
        if not token or not event_id:
            return
        httpx.delete(
            f"{GOOGLE_API}/calendars/primary/events/{event_id}",
            params={"sendUpdates": "all"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=15,
        )


_provider = None


def get_calendar():
    global _provider
    if _provider is None:
        _provider = GoogleCalendar() if settings.use_google_calendar else FakeCalendar()
    return _provider


def set_calendar(provider) -> None:
    global _provider
    _provider = provider
