# AI Media Factory OS
Cloud-portable, human-approved social media production workspace.

## MVP
A server-rendered FastAPI dashboard and PostgreSQL content pipeline. Create ideas, move them through production, and track them across platforms. The eight agent roles are planned, not running AI workers. No external publishing or paid generation is enabled.

## Run
Copy .env.example to .env, set unique strong passwords, then run docker compose up --build -d. Open http://localhost:8000 and authenticate with ADMIN_USER and ADMIN_PASSWORD. For remote use, place behind an HTTPS reverse proxy; do not expose PostgreSQL or plain HTTP. Back up the database volume regularly.

## Roadmap
1. Persistent content pipeline (MVP).
2. Agent job queue and research/script integrations.
3. Higgsfield authentication and credit approval gates.
4. Media storage and editing workers.
5. Official social publishing integrations and analytics.

Never commit credentials, tokens or private media. Hosting and external provider access are not included.
