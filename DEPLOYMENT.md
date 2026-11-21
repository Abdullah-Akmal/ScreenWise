# ScreenWise deployment and pilot runbook

## Production configuration

Copy `.env.example` to the deployment secret store and set:

- `APP_ENV=production`
- A random `JWT_SECRET` of at least 32 characters
- `COOKIE_SECURE=true`
- `FRONTEND_URL` and `API_URL` to the public HTTPS URLs
- `SENTRY_DSN` and an appropriate `SENTRY_TRACES_SAMPLE_RATE`
- PostgreSQL, Redis, object storage, SMTP, and Google Calendar credentials

The API rejects production startup when the JWT secret, secure cookies, or Sentry DSN are unsafe or missing. Do not use the development database, Redis, MinIO, or Mailpit credentials in production.

## Services

Run the API, Celery worker, Celery beat, PostgreSQL/pgvector, Redis, and object storage as separate durable services. Apply migrations before starting the API:

```text
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
celery -A app.workers.celery_app worker -l info
celery -A app.workers.celery_app beat -l info
```

The frontend is deployed with `NEXT_PUBLIC_API_URL` set to the public API URL:

```text
npm run build
npm run start
```

## Health and monitoring

- `GET /health` is the liveness probe.
- `GET /health/ready` is the readiness probe and verifies database connectivity.
- Send application errors to Sentry with `SENTRY_DSN`; personally identifying request data is disabled.
- Alert on repeated readiness failures, worker task failures, elevated 5xx responses, and booking email failures.

## Pilot onboarding checklist

1. Create the organization from the landing page.
2. Create a job and review its scoring criteria.
3. Upload representative CVs and manually review the first scores.
4. Configure an interview type and connect Google Calendar, if available.
5. Invite one internal test candidate and complete booking, rescheduling, and cancellation.
6. Confirm reminder/follow-up emails, audit events, retention settings, and deletion behavior.
7. Collect pilot feedback from Settings and review submissions through `GET /feedback`.
