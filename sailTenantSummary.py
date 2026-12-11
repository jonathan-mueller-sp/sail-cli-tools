# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyjwt", "icecream"]
# ///
"""Short ISC tenant summary using exclusively the SailPoint CLI (`sail`).

Examples:
    uv run sailTenantSummary.py                      # active sail environment
    uv run sailTenantSummary.py --env <tenant-name>
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Dict, List

from sailCliRunner import (
    SailCliError,
    ensure_sail_env,
    load_env_metadata,
    sail_api,
)


def as_list(payload: Any) -> List[Dict[str, Any]]:
    return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []


def main() -> int:
    parser = argparse.ArgumentParser(description="Short ISC tenant summary via `sail` CLI.")
    parser.add_argument(
        "-e",
        "--env",
        default=None,
        help="SailPoint CLI environment name (default: active `sail` environment)",
    )
    parser.add_argument(
        "--token-file",
        default=None,
        help="Optional access token file if the sail environment needs to be created",
    )
    args = parser.parse_args()

    try:
        env_name = ensure_sail_env(args.env, token_file=args.token_file)
        sources = as_list(sail_api("get", "/v2024/sources", env_name=env_name, query={"limit": 250}))
        profiles = as_list(
            sail_api("get", "/v2024/identity-profiles", env_name=env_name, query={"limit": 250})
        )
        transforms = as_list(
            sail_api("get", "/v2024/transforms", env_name=env_name, query={"limit": 250})
        )
        public_cfg = sail_api("get", "/v3/public-identities-config", env_name=env_name)
    except SailCliError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    authoritative = sum(1 for s in sources if s.get("authoritative"))
    identities = sum(int(p.get("identityCount") or 0) for p in profiles)

    print(f"Tenant:                    {env_name or '(active sail environment)'}")
    print(f"Sources:                   {len(sources)} ({authoritative} authoritative)")
    print(f"Identity Profiles:         {len(profiles)}")
    print(f"Identities (via profiles): {identities}")
    print(f"Transforms:                {len(transforms)}")
    print(f"Public identities cfg:     {'OK' if public_cfg is not None else 'missing'}")

    if env_name:
        meta = load_env_metadata(env_name).get("sail")
        if isinstance(meta, dict):
            print(
                f"Sail env metadata:         createdAt={meta.get('createdAt')}, "
                f"patId={meta.get('patId')}, createdBy={meta.get('createdBy')}"
            )

    if profiles:
        print("\nIdentity Profiles (priority, identities):")
        for profile in sorted(profiles, key=lambda p: p.get("priority") or 0):
            print(
                f"  - [{profile.get('priority')}] {profile.get('name')} "
                f"(identities={profile.get('identityCount')})"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
