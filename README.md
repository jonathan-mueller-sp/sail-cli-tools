# sail-cli-tools

Tools for SailPoint Identity Security Cloud (ISC) powered exclusively by the SailPoint CLI (`sail`).

- **PATs / Credentials** are stored exclusively in the `sail` CLI (never in `.env.*`).
- **`.env.<tenant>`** stores non-secret metadata only (e.g. when the `sail` environment was created, which PAT ID was used, and by which user).

| File | Purpose |
|---|---|
| `sailCliRunner.py` | Core helpers (`sail_api`, `run_sail`, `ensure_sail_env`, `load_env_metadata`, `update_env_metadata`). Creates missing `sail` environments from an ISC access token. |
| `sailTenantSummary.py` | Example script: short tenant summary (sources, identity profiles, identities, transforms, and metadata). |
| `checkSailEnvs.py` | Checks one or all `sail` environments for reachability and optionally removes expired ones after confirmation (`sail env delete` + `.env.<name>`). |
| `inviteIscAdmin.py` | Creates an account in `ISC Admins`, grants `ORG_ADMIN`, and sends the invitation email (validates email syntax + DNS MX/A). |
| `newEnvironment.py` | Reads an ISC access token (clipboard, file, or stdin) and decodes it. |
| `newSailCli.py` | Drives the interactive `sail env create` prompt sequence. |
| `.cursor/rules/sail-cli.mdc` | Cursor project rule. |
| `.cursor/skills/sail-cli-workflow/SKILL.md` | Cursor agent skill for managing `sail` environments and authoring new scripts. |
| `.cursor/skills/invite-isc-admin/SKILL.md` | Cursor agent skill for inviting ISC admins via `inviteIscAdmin.py`. |

## Setup on a Fresh Mac

No manual `venv` required. `uv` creates the environment automatically on first run (via PEP-723 headers in the scripts).

```bash
# Homebrew (if not installed yet)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

brew install uv
brew install sailpoint-oss/tap/sailpoint-cli

uv --version
sail --version
```

## Usage

```bash
cd sail-cli-tools

# Check or create a sail environment (copy ISC access token to clipboard -> press Enter)
uv run sailCliRunner.py --env <tenant-name>

# Short tenant summary
uv run sailTenantSummary.py --env <tenant-name>
uv run sailTenantSummary.py            # active sail environment

# Check reachability of one or all sail environments and optionally prune expired ones
uv run checkSailEnvs.py
uv run checkSailEnvs.py <tenant-name>

# Invite a new ISC Admin (prompts for email if -m is omitted)
uv run inviteIscAdmin.py -e <tenant-name>
uv run inviteIscAdmin.py -e <tenant-name> -m firstname.lastname@example.com

# Run any script with automatic environment verification
uv run sailCliRunner.py --env <tenant-name> --run sailTenantSummary.py
```

## `.env.<tenant>` (Metadata Only)

Example:
```json
{
    "baseUrl": "https://example-poc.api.identitynow-demo.com",
    "name": "SailCLI @ example-poc",
    "sail": {
        "env": "example-poc",
        "org": "example-poc",
        "createdAt": "2026-12-11T13:25:00+00:00",
        "patId": "...",
        "patName": "SailCLI @ example-poc",
        "createdBy": "username"
    }
}
```

`.env.*` and `*.postman_environment.json` are listed in `.gitignore`.

## Contributing

- `main` is protected: no direct pushes, no force pushes, and every change needs a pull request with at least one approval.
- Development happens on the personal branch `jonathan`.
- To release work to `main`:
  1. Sync the branch: `git switch jonathan && git fetch origin && git merge origin/main`
  2. Push and open a pull request into `main`: `git push origin jonathan` and `gh pr create --base main --head jonathan`
  3. After approval, merge with **squash merge**.
  4. Reset the branch to the new `main`: `git fetch origin && git reset --hard origin/main && git push --force-with-lease origin jonathan`
- Do not rewrite history on `main`.
