---
name: invite-isc-admin
description: Create an ISC Admins account, assign ORG_ADMIN capability, and send an invitation email on a SailPoint ISC tenant using inviteIscAdmin.py. Use when the user asks to add, invite, or promote someone as an ISC admin on a tenant.
---

# Invite ISC Admin

Creates an account in the `ISC Admins` source, grants `ORG_ADMIN` on the auth-user, and triggers the ISC invitation email using `inviteIscAdmin.py` (powered exclusively by `sail api`).

## Prerequisites

- A working `sail` CLI environment for the target tenant (e.g. `example-poc`).
- If unsure whether the environment exists or is valid, verify first from the repository root:
  ```bash
  uv run checkSailEnvs.py <tenant-name>
  ```

## Workflow

1. Confirm target `<tenant-name>` and email address (`firstname.lastname@example.com`) from the user's request.
2. Run `inviteIscAdmin.py` from the repository root:
   ```bash
   uv run inviteIscAdmin.py -e <tenant-name> -m <email>
   ```
   - Omit `-m <email>` for interactive mode (prompts for email).
   - Optional overrides: `--first <First>`, `--last <Last>`, `-s "<Source Name>"` (default: `ISC Admins`), `--lifecycle-state <state>` (default: `active`).
3. What the script does automatically:
   - Validates email syntax and checks domain MX/A DNS records.
   - Looks up the `ISC Admins` source and its account schema.
   - Creates the account via `POST /v3/accounts` if it does not already exist (skips creation if already present).
   - Waits for the correlated identity (`GET /v2025/identities`).
   - Ensures `ORG_ADMIN` capability via `PATCH /v2024/auth-users/{id}`.
   - Sends the invitation via `POST /v2024/identities/invite`.

## Examples

```bash
# Invite with email passed directly
uv run inviteIscAdmin.py -e example-poc -m firstname.lastname@example.com

# Interactive prompt for email
uv run inviteIscAdmin.py -e example-poc
```
