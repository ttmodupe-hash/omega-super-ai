# Omega on Railway

1. Select **Deploy from GitHub repo** and choose the approved branch of
   `ttmodupe-hash/omega-super-ai`. Railway uses the root Dockerfile and runs
   `bash start.sh`. The builder and runtime use Python 3.12.
2. Select **Add PostgreSQL**. Reference its `DATABASE_URL` from the app service.
   PostgreSQL is required for the migration chain, row-level security and wallet
   ledger. Confirm that a database backup is available before migration.
3. Configure service variables at runtime. Set `LUQI_ENV=production` and provision
   separate random secrets for `LUQI_ADMIN_SECRET` and `JWT_SECRET_SIGNING_KEY`.
   Configure approved provider credentials such as `KIMI_API_KEY` only where
   needed. Keep credentials out of Docker arguments, logs and source control.
4. Keep one replica until shared state has been configured and tested using
   `STATE_BACKEND=redis` and `REDIS_URL`. Treat local files as EPHEMERAL.
   Verify persistence and restoration before relying on any local journal.
5. Check the deployment log for the migration result. The wrapper runs
   `alembic upgrade head` on supported PostgreSQL URLs. With
   `LUQI_ENV=production`, missing or unsupported database settings, a failed
   migration or a database initialization error stop startup. Keep the previous
   revision available while investigating failures. Development environments
   can still run with degraded database access. Check schema and wallet
   readiness separately before allowing writes.
6. Use **Generate Domain** for a Railway domain or configure a custom domain
   and DNS target. Set `PUBLIC_BASE_URL` to the approved HTTPS origin.
7. Verify the exact deployment revision in Railway. Check that `/v1/health`
   responds directly with HTTP 200, service `omega-luqi-ai` and status
   `operational`. This endpoint confirms process identity and liveness only.
   It cannot establish the deployed commit, database readiness, sandbox
   availability or provider access. Verify those separately before promotion.
