# ALTRON V27 — primary application

The active application is the private FastAPI dashboard in `web/altron_web`. The legacy Node dashboard, root Vercel routing, and Node entrypoint are removed from this deployment branch. Historical code remains in Git history and the original main branch. Other legacy connectors are retained for future integration, not executed by this deployment.

## Deploy on a persistent Docker host
1. Copy `web/.env.production.example` to a private root `.env.production` file. Set the actual HTTPS origin and a strong random setup token. Never commit secrets.
2. Run `docker compose up -d --build` from the repository root.
3. Configure an HTTPS reverse proxy to localhost:8765. The service intentionally binds only to localhost.
4. Complete the owner setup screen, remove the setup token, and restart services.
5. Verify login, password change, private API access, worker readiness, backup and restore.

The named volume is shared by web and worker. Do not deploy this architecture as a Vercel serverless function: SQLite, persistent media and the continuous worker require persistent hosting. No live provider actions are enabled by this change. See web/V24_DEPLOYMENT_CHECKLIST.md and web/V27_RELEASE_NOTES.md. Production deployment and runtime tests are pending.
