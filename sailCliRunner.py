# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyjwt", "icecream"]
# ///
"""SailPoint CLI (`sail`) runner and environment/metadata helper.

- PATs are stored exclusively in the SailPoint CLI (`sail`), never in `.env.*` files.
- `.env.<env>` is used only for non-secret metadata (e.g. when the sail env was
  created, which PAT ID/name was used, by which user, plus custom notes/owner).
- If a requested `sail` environment does not exist yet, prompts for an ISC Access
  Token (clipboard / --token-file / stdin), creates a PAT in ISC, registers the
  environment in `sail`, verifies it, and writes metadata to `.env.<env>`.

Examples:
    uv run sailCliRunner.py --env <tenant-name>
    uv run sailCliRunner.py --env <tenant-name> --json
    uv run sailCliRunner.py --env <tenant-name> --run sailTenantSummary.py
"""

from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

import newEnvironment
import newSailCli

HERE = Path(__file__).resolve().parent


class SailCliError(RuntimeError):
    """Raised when a `sail` CLI invocation fails."""


def _ensure_sail() -> str:
    binary = shutil.which("sail")
    if not binary:
        raise SailCliError(
            "`sail` binary not found in PATH (brew install sailpoint-oss/tap/sailpoint-cli)"
        )
    return binary


def run_sail(
    args: List[str],
    *,
    env_name: Optional[str] = None,
    input_data: Optional[str] = None,
    timeout: int = 120,
) -> str:
    """Execute a `sail` subcommand and return combined stdout/stderr."""
    binary = _ensure_sail()
    cmd = [binary]
    if env_name:
        cmd.extend(["--env", env_name])
    cmd.extend(args)

    result = subprocess.run(
        cmd,
        input=input_data,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        err = (result.stderr or result.stdout).strip()
        raise SailCliError(f"`{' '.join(cmd)}` failed (exit {result.returncode}): {err}")
    # `sail api` may place the JSON body on stderr, so return both streams.
    return result.stdout + "\n" + result.stderr


def parse_sail_json(output: str) -> Any:
    """Extract JSON payload from `sail api` output (ignoring leading/trailing log lines)."""
    decoder = json.JSONDecoder()
    lines = output.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(("{", "[")):
            text = "\n".join(lines[index:])
            try:
                value, _ = decoder.raw_decode(text)
                return value
            except json.JSONDecodeError:
                continue
    return None


def sail_api(
    method: str,
    endpoint: str,
    *,
    env_name: Optional[str] = None,
    query: Optional[Dict[str, Any]] = None,
    payload: Any = None,
    headers: Optional[Dict[str, str]] = None,
) -> Any:
    """Call `sail api <method> <endpoint>` and parse the JSON response."""
    args = ["api", method.lower(), endpoint]
    for key, value in (query or {}).items():
        args.extend(["-q", f"{key}={value}"])
    for key, value in (headers or {}).items():
        args.extend(["-H", f"{key}: {value}"])

    input_str = json.dumps(payload) if payload is not None else None
    output = run_sail(args, env_name=env_name, input_data=input_str)
    return parse_sail_json(output)


def load_env_metadata(env_name: str) -> Dict[str, Any]:
    """Read non-secret metadata from `.env.<env_name>` (empty dict if missing)."""
    path = HERE / f".env.{env_name}"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def update_env_metadata(env_name: str, updates: Dict[str, Any]) -> Path:
    """Merge non-secret metadata into `.env.<env_name>`."""
    path = HERE / f".env.{env_name}"
    existing = load_env_metadata(env_name)
    existing.update(updates)
    path.write_text(json.dumps(existing, indent=4) + "\n", encoding="utf-8")
    return path


def _create_pat_from_access_token(
    base_url: str, org: str, access_token: str, pat_name: str = "SailCLI"
) -> Dict[str, Any]:
    """Create a Personal Access Token in ISC using a short-lived user access token."""
    url = f"{base_url.rstrip('/')}/personal-access-tokens/v1"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-SailPoint-Experimental": "True",
        "Authorization": f"Bearer {access_token}",
    }
    payload = {
        "name": f"{pat_name} @ {org}",
        "scope": ["sp:scopes:all"],
        "userAwareTokenNeverExpires": True,
        "accessTokenValiditySeconds": 36900,
        "expirationDate": None,
        "integrationId": None,
    }
    response = requests.post(url, headers=headers, json=payload, timeout=60)
    if response.status_code >= 400:
        raise SailCliError(
            f"failed to create PAT in ISC ({url}): HTTP {response.status_code} {response.text}"
        )
    created = response.json()
    if not isinstance(created, dict) or not created.get("id") or not created.get("secret"):
        raise SailCliError("PAT creation response missing 'id' or 'secret'")
    return created


def _prompt_and_create_env(
    env_name: Optional[str], token_file: Optional[str] = None
) -> str:
    """Read an ISC access token, create a PAT, register the sail env, write metadata."""
    _ensure_sail()
    if env_name:
        print(f"SailPoint CLI environment '{env_name}' not found. Creating it from access token...")
    else:
        print("Creating SailPoint CLI environment from access token...")

    if not token_file:
        print(
            "Get the ISC access token from your tenant's /ui/session page, "
            "e.g. https://<tenant-host>/ui/session"
        )

    raw_token = newEnvironment.read_access_token(token_file)
    token_data = newEnvironment.decode_identity_token(raw_token)
    if not token_data:
        raise SailCliError("could not decode access token")

    org = token_data.get("org")
    base_url = token_data.get("baseUrl")
    access_token = token_data.get("jwt_string")
    username = token_data.get("username")
    if not org or not base_url or not access_token:
        raise SailCliError("decoded access token missing org, baseUrl, or jwt_string")

    target_name = env_name or org
    if env_name and env_name != org:
        print(f"Note: token org is '{org}', registering sail environment as '{target_name}'.")

    print(f"Token decoded: org={org}, baseUrl={base_url}, user={username}")
    pat = _create_pat_from_access_token(base_url, org, access_token)
    client_id = str(pat["id"])
    client_secret = str(pat["secret"])
    pat_name = str(pat.get("name") or f"SailCLI @ {org}")
    print(f"Created PAT in ISC (id={newSailCli.mask(client_id)})")

    tenant = newSailCli.tenant_url(base_url)
    creds = {"id": client_id, "secret": client_secret}
    shown = newSailCli.drive(["env", "create", target_name], creds, tenant)
    if "already exists" in shown:
        raise SailCliError(f"environment '{target_name}' already exists")
    print(f"Created sail environment '{target_name}'")

    res = subprocess.run(
        ["sail", "api", "get", "/v3/public-identities-config", "--env", target_name],
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    if res.returncode != 0:
        tail = newSailCli.redact(
            (res.stderr or res.stdout or "").strip(), client_secret, client_id
        ).splitlines()
        raise SailCliError(
            f"verify read failed (exit {res.returncode}): {tail[-1] if tail else 'no output'}"
        )
    print("Verify read: OK")

    meta_path = update_env_metadata(
        target_name,
        {
            "baseUrl": base_url,
            "name": pat_name,
            "sail": {
                "env": target_name,
                "org": org,
                "createdAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "patId": client_id,
                "patName": pat_name,
                "createdBy": username,
            },
        },
    )
    print(f"Metadata written to {meta_path.name} (no secrets stored)")
    return target_name


def ensure_sail_env(
    env_name: Optional[str], token_file: Optional[str] = None
) -> Optional[str]:
    """Ensure the given sail environment exists; prompt for access token & create if missing."""
    _ensure_sail()
    if not env_name:
        return None
    if not newSailCli.env_exists(env_name):
        return _prompt_and_create_env(env_name, token_file=token_file)
    return env_name


def get_tenant_overview(env_name: Optional[str]) -> Dict[str, Any]:
    sources = sail_api("get", "/v2024/sources", env_name=env_name, query={"limit": 250}) or []
    profiles = (
        sail_api("get", "/v2024/identity-profiles", env_name=env_name, query={"limit": 250}) or []
    )
    return {
        "environment": env_name or "(active sail environment)",
        "sourceCount": len(sources) if isinstance(sources, list) else 0,
        "identityProfileCount": len(profiles) if isinstance(profiles, list) else 0,
        "sources": [
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "type": s.get("type"),
                "authoritative": s.get("authoritative"),
            }
            for s in (sources if isinstance(sources, list) else [])
            if isinstance(s, dict)
        ],
        "identityProfiles": [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "priority": p.get("priority"),
                "identityCount": p.get("identityCount"),
                "authoritativeSource": (p.get("authoritativeSource") or {}).get("name"),
            }
            for p in (profiles if isinstance(profiles, list) else [])
            if isinstance(p, dict)
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="sailCliRunner.py",
        description=(
            "Ensure a SailPoint CLI (`sail`) environment exists (creating it from an "
            "ISC access token if needed) and optionally run a script against it."
        ),
    )
    parser.add_argument(
        "--env",
        default=None,
        help="SailPoint CLI environment name (default: active `sail` environment)",
    )
    parser.add_argument(
        "--token-file",
        default=None,
        help="Optional file containing the access token (JWT, 'Bearer ...' or JSON)",
    )
    parser.add_argument(
        "--run",
        dest="script",
        default=None,
        help="Python script to run with `--env <env>`",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print raw JSON overview instead of a compact summary",
    )
    parser.add_argument(
        "script_args",
        nargs=argparse.REMAINDER,
        help="Extra arguments forwarded to --run script (prefix with `--` if needed)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        env_name = ensure_sail_env(args.env, token_file=args.token_file)

        if args.script:
            extra = list(args.script_args)
            if extra and extra[0] == "--":
                extra = extra[1:]
            cmd = [sys.executable, args.script]
            if env_name:
                cmd.extend(["--env", env_name])
            cmd.extend(extra)
            return subprocess.run(cmd, check=False).returncode

        overview = get_tenant_overview(env_name)
    except SailCliError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(overview, indent=2))
        return 0

    print(f"Environment:       {overview['environment']}")
    print(f"Sources:           {overview['sourceCount']}")
    print(f"Identity Profiles: {overview['identityProfileCount']}")
    print("\nIdentity Profiles:")
    for profile in overview["identityProfiles"]:
        print(
            f"  - [{profile['priority']}] {profile['name']} "
            f"(source={profile['authoritativeSource']}, identities={profile['identityCount']})"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
