# Higgsfield cloud integration

The first 5-second vertical Seedance 2.5 pilot completed through the ChatGPT connector. The application itself has not yet authenticated to Higgsfield.

## Deployment checklist

On the intended Linux host, under a dedicated unprivileged service account:

1. Install a supported Node.js version and the official CLI: `npm install -g @higgsfield/cli`.
2. Check `higgsfield version`.
3. Run `higgsfield auth login`; the account owner must complete browser authorization. On a headless server, verify the CLI's supported manual authorization flow.
4. Run `higgsfield account status` and confirm the correct billing workspace and credit balance.
5. Check `higgsfield generate cost --help`, `higgsfield generate create --help` and `higgsfield generate get --help` against the installed release before enabling an adapter.

Never put login tokens, credentials files, account status output, or private media URLs in this public repository or CI logs. Keep the service account credential store private and persistent. Session expiry must pause production and require reauthorization, not trigger repeated spending.

## Production controls

- Default video production to disabled.
- Quote the exact model and parameters before approval.
- Enforce a daily credit budget and reserve credits transactionally before submission.
- Persist provider job IDs; poll existing jobs instead of resubmitting after a timeout.
- Treat unknown submission outcomes as manual reconciliation cases.
- Never allow generated prompts to execute shell commands.
- Separate generation from publishing; publishing requires a distinct approval.

CLI uses subscription credits; web unlimited allowances do not carry over. A persistent cloud host and a real authenticated CLI test remain prerequisites.

Official documentation:
- https://higgsfield.ai/cli
- https://github.com/higgsfield-ai/cli
