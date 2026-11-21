"""Sign-up, login, team members and organization settings."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from zoneinfo import available_timezones

from app.config import settings
from app.db import get_db
from app.deps import admin, current_user, owned, rate_limit, scoped
from app.models import AuditLog, Organization, User
from app.security import COOKIE_NAME, create_token, hash_password, verify_password
from app.services import audit, llm
from app.services.email import DEFAULT_TEMPLATES

router = APIRouter()
ROLES = ("admin", "recruiter", "interviewer")


class SignupIn(BaseModel):
    org_name: str = Field(min_length=2, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    role: str = "recruiter"
    password: str = Field(min_length=8, max_length=128)


class MemberPatch(BaseModel):
    name: str | None = None
    role: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class SettingsIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    retention_months: int | None = Field(default=None, ge=1, le=120)
    anonymised_mode: bool | None = None
    timezone: str | None = None
    rejection_email_enabled: bool | None = None
    rejection_email_delay_hours: int | None = Field(default=None, ge=0, le=720)
    email_templates: dict[str, dict[str, str]] | None = None


def user_out(u: User) -> dict:
    return {
        "id": str(u.id),
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "calendar_connected": bool(u.google_tokens),
    }


def org_out(o: Organization) -> dict:
    return {
        "id": str(o.id),
        "name": o.name,
        "plan": o.plan,
        "retention_months": o.retention_months,
        "anonymised_mode": o.anonymised_mode,
        "timezone": o.timezone,
        "rejection_email_enabled": o.rejection_email_enabled,
        "rejection_email_delay_hours": o.rejection_email_delay_hours,
    }


def _set_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_token(str(user.id), str(user.org_id)),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.jwt_expire_hours * 3600,
        path="/",
    )


@router.post("/auth/signup", dependencies=[Depends(rate_limit("signup", 10, 3600))])
def signup(body: SignupIn, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    org = Organization(name=body.org_name.strip())
    db.add(org)
    db.flush()
    user = User(org_id=org.id, email=email, name=body.name.strip(), password_hash=hash_password(body.password), role="admin")
    db.add(user)
    db.flush()
    audit.record(db, org_id=org.id, user=user, action="org.signup", entity="organization", entity_id=org.id)
    db.commit()
    _set_cookie(response, user)
    return {"user": user_out(user), "org": org_out(org)}


@router.post("/auth/login", dependencies=[Depends(rate_limit("login", 20, 300))])
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    _set_cookie(response, user)
    return {"user": user_out(user), "org": org_out(user.org)}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {
        "user": user_out(user),
        "org": org_out(user.org),
        "ai": {"provider": llm.get_provider().name, "demo": llm.is_fake()},
        "calendar": {"provider": "google" if settings.use_google_calendar else "fake"},
    }


# ----------------------------------------------------------------- team


@router.get("/team")
def list_team(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(scoped(User, user).order_by(User.created_at))]


@router.post("/team")
def add_member(body: MemberIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(422, "Role must be admin, recruiter or interviewer")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    member = User(org_id=user.org_id, email=email, name=body.name.strip(), password_hash=hash_password(body.password), role=body.role)
    db.add(member)
    db.flush()
    audit.record(db, org_id=user.org_id, user=user, action="team.add", entity="user", entity_id=member.id, detail={"role": body.role})
    db.commit()
    return user_out(member)


@router.patch("/team/{member_id}")
def update_member(member_id: uuid.UUID, body: MemberPatch, user: User = Depends(admin), db: Session = Depends(get_db)):
    member = owned(db, User, member_id, user)
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(422, "Role must be admin, recruiter or interviewer")
        if member.id == user.id and body.role != "admin":
            raise HTTPException(422, "You cannot remove your own admin role")
        member.role = body.role
    if body.name:
        member.name = body.name.strip()
    if body.password:
        member.password_hash = hash_password(body.password)
    audit.record(db, org_id=user.org_id, user=user, action="team.update", entity="user", entity_id=member.id,
                 detail={"role": member.role, "password_reset": bool(body.password)})
    db.commit()
    return user_out(member)


@router.delete("/team/{member_id}")
def remove_member(member_id: uuid.UUID, user: User = Depends(admin), db: Session = Depends(get_db)):
    member = owned(db, User, member_id, user)
    if member.id == user.id:
        raise HTTPException(422, "You cannot remove yourself")
    audit.record(db, org_id=user.org_id, user=user, action="team.remove", entity="user", entity_id=member.id, detail={"email": member.email})
    db.delete(member)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------- settings


@router.get("/settings")
def get_settings_(user: User = Depends(current_user)):
    org = user.org
    templates = {}
    for name, base in DEFAULT_TEMPLATES.items():
        override = (org.email_templates or {}).get(name) or {}
        templates[name] = {
            "subject": override.get("subject") or base["subject"],
            "body": override.get("body") or base["body"],
            "customised": bool(override),
        }
    return {**org_out(org), "email_templates": templates}


@router.put("/settings")
def update_settings(body: SettingsIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    changes = body.model_dump(exclude_none=True)
    if "timezone" in changes and changes["timezone"] not in available_timezones():
        raise HTTPException(422, "Unknown time zone")
    if "email_templates" in changes:
        cleaned = {}
        for name, tpl in changes["email_templates"].items():
            if name not in DEFAULT_TEMPLATES:
                raise HTTPException(422, f"Unknown email template '{name}'")
            base = DEFAULT_TEMPLATES[name]
            subject, text = (tpl.get("subject") or "").strip(), (tpl.get("body") or "").strip()
            if (subject and subject != base["subject"]) or (text and text != base["body"]):
                cleaned[name] = {"subject": subject or base["subject"], "body": text or base["body"]}
        changes["email_templates"] = cleaned
    for key, value in changes.items():
        setattr(org, key, value.strip() if key == "name" else value)
    audit.record(db, org_id=org.id, user=user, action="settings.update", entity="organization", entity_id=org.id,
                 detail={"fields": sorted(changes)})
    db.commit()
    return get_settings_(user=db.get(User, user.id))


@router.get("/audit")
def audit_log(limit: int = 100, offset: int = 0, user: User = Depends(admin), db: Session = Depends(get_db)):
    rows = db.scalars(scoped(AuditLog, user).order_by(AuditLog.at.desc()).limit(min(limit, 500)).offset(offset)).all()
    names = {u.id: u.name for u in db.scalars(scoped(User, user))}
    return [
        {
            "id": str(r.id),
            "at": r.at.isoformat(),
            "user": names.get(r.user_id) if r.user_id else "System / candidate",
            "action": r.action,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "detail": r.detail,
        }
        for r in rows
    ]
