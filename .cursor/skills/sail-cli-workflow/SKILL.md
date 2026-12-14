---
name: sail-cli-workflow
description: >-
  Manage SailPoint Identity Security Cloud (ISC) tenants and write scripts
  using the SailPoint CLI (`sail`) and `uv` in sail-cli-tools. Use when
  checking or creating sail environments, pruning expired demo tenants,
  running tenant summaries, or authoring new ISC scripts in this repository.
---

# SailPoint CLI Workflow (`sail-cli-tools`)

Use this skill when working with SailPoint ISC tenants or authoring Python scripts in `sail-cli-tools`.

## Core Principles

1. **Delegate authentication to `sail`:** Never store PAT secrets in `.env.*` files and never build custom OAuth/token flows with `requests` + `getToken`.
2. **Use `uv run` with PEP-723 headers:** Every standalone script starts with a `# /// script` block so it runs on a fresh Mac without a manual `venv`.
3. **Keep `.env.<tenant>` non-secret:** Only store metadata (e.g. `sail.createdAt`, `sail.patId`, `sail.patName`, `sail.createdBy`, `owner`, notes) via `load_env_metadata()` / `update_env_metadata()`.
4. **English & placeholders only:** Write all comments, docstrings, CLI prompts, README updates, and commit messages in English. Never include real tenant IDs, org names, or PAT IDs—use `<tenant-name>`, `example-poc`, or `https://example-poc.api.identitynow-demo.com`.

## Common Workflows

### 1. Ensure or Create a `sail` Environment

```bash
uv run sailCliRunner.py --env <tenant-name>
```

- If `<tenant-name>` is missing from `~/.sailpoint/config.yaml`, the script prompts for an ISC access token (clipboard, `--token-file <path>`, or stdin), creates a PAT (`SailCLI @ <org>`) in ISC, registers the environment via `sail env create`, verifies it against `/v3/public-identities-config`, and writes non-secret metadata to `.env.<tenant-name>`.

### 2. Summarize a Tenant

```bash
uv run sailTenantSummary.py --env <tenant-name>
uv run sailTenantSummary.py            # active sail environment
```

### 3. Check & Prune Expired Demo Tenants

```bash
uv run checkSailEnvs.py                # check all sail environments
uv run checkSailEnvs.py <tenant-name>  # check a single environment
```

- Tests `/v3/public-identities-config` per environment and prompts before running `sail env delete <name>` and removing `.env.<name>`.

## Authoring New Scripts

Follow this pattern for new scripts in `sail-cli-tools`:

```python
# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyjwt", "icecream"]
# ///
"""Short English description of the script."""

from __future__ import annotations

import argparse
import sys

from sailCliRunner import SailCliError, ensure_sail_env, sail_api


def main() -> int:
    parser = argparse.ArgumentParser(description="...")
    parser.add_argument("-e", "--env", default=None, help="SailPoint CLI environment name")
    args = parser.parse_args()

    try:
        env_name = ensure_sail_env(args.env)
        data = sail_api("get", "/v2024/sources", env_name=env_name, query={"limit": 250})
    except SailCliError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Found {len(data or [])} sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

## Verification Before Committing

- Run `python3 -m py_compile *.py` (matches `.github/workflows/ci.yml`).
- Confirm no real tenant IDs, secrets, `.env.*`, or `*.postman_environment.json` files are staged.
