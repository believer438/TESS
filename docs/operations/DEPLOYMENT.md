# Deployment

For local development: copy `.env.example` to `.env`, install `requirements.txt`, run Alembic, then start `uvicorn` with `PYTHONPATH=.`. With Docker, `docker compose up --build` starts API, worker, PostgreSQL and Redis together.

For Supabase, set `DATABASE_URL` to the pooler URL and run `alembic upgrade head` from `ia`. Set `TESS_EXTERNAL_MODE=SANDBOX` or `PRODUCTION` only after provider adapters, webhook signing and domain policies are configured.
