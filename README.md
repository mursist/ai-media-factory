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

## v0.3
Eight text-agent draft roles, persistent worker queue, pause control, Istanbul scheduling and manual USD/credit ledger. Worker defaults to disabled and queue paused. Configure your own compatible LLM credentials outside GitHub, then enable the worker and resume the queue. No publishing or video generation occurs. See docs/INTEGRATIONS.md for remaining requirements.

## Four-channel portfolio / Windows setup

The initial database seeds four proposed YouTube profiles and 20 draft ideas unless SEED_PORTFOLIO=false. These are local records, not real YouTube channels. Names and handles are not checked for availability.

Windows: install and start Docker Desktop, clone this repo into a user-owned folder, then run `powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\setup-windows.ps1` from that folder. Existing .env is preserved; generated passwords and Groq key stay local. Review .env privately, never commit it. Dashboard: http://localhost:8000. The worker is paused by default. Select a draft and create an eight-agent pipeline; resume only when ready to use Groq quota. No video creation or publication is enabled. The queue stores draft dependencies and prior context.

The GitHub workflow Portfolio integration test exercises the Docker stack without provider keys or credits. See config/channel-portfolio.json and docs/HIGGSFIELD_SETUP.md. YouTube account creation, authorization, child audience settings, media generation/editing, publishing, and remote hosting still require separate implementation or account-owner actions.

## v0.5 — local production tools
The dashboard contains a CSS pixel office driven by the recent real jobs (refresh to update). The tea animation is decorative. See `docs/LOCAL_PRODUCTION_TR.md` for optional media, Telegram, Higgsfield CLI, YouTube OAuth/analytics, backup and launch instructions. The first-month editorial plan is in `config/first-month-plan.json`. No automatic external publication or paid generation is enabled. The YouTube uploader deliberately only uploads private videos after confirmation. IG/TikTok publishing, live trend retrieval, automated premium production, and cloud hosting are not implemented. All external integrations require owner credentials and live acceptance tests.

## v0.7 — integrated local planning and rendering
Opt-in automatic text drafting (1–4 new chains/day), fair channel selection from existing ideas, draft export, authenticated local render queue, MP4 download and hash-checked local review. All remain paused by default. No automatic external publication or paid generation. Windows startup and readiness helpers included. See docs/LOCAL_PRODUCTION_TR.md for remaining live account and host tests.
