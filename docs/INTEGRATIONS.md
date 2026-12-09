# Integration and go-live checklist

## Text agents
The worker uses an OpenAI-compatible text endpoint. Configure LLM_BASE_URL, LLM_MODEL, LLM_API_KEY and WORKER_ENABLED=true in the deployment environment. Provider free quota and model access must be verified. The worker produces drafts only; SCOUT is not live research and ECHO does not render.

## Higgsfield
Verify official CLI/MCP authentication, plan credit usage, model access, and unattended cloud execution with a small approved test. Do not store browser cookies or secrets in GitHub. A credit estimate is not a confirmed charge. Start with manual generation, record actual costs, and import results. Automatic generation remains disabled until a supported adapter is tested.

## Publishing
YouTube: OAuth consent, upload scope, API project and audit requirements.
Instagram: professional account, supported login flow and publishing permissions.
TikTok: Content Posting API approval, creator authorization and required posting UX.
Keep publication manual until each provider integration is verified. No browser bot or password collection.

## Deployment
Use Docker Compose on an always-on Linux host; expose only HTTPS through a reverse proxy. Set unique admin and DB passwords. Keep worker disabled until provider quotas are configured. Backup the DB and media outside the host, test restore, and monitor uptime and disk usage. GitHub is source storage, not a persistent application server.

## Remaining milestones
- Live trend retrieval and source verification.
- Media upload/storage, FFmpeg rendering and voice/ASR.
- Higgsfield approved generation adapter.
- Telegram approval, official social posting, platform analytics.
- Multi-user roles, audit, full integration tests and production deployment.
