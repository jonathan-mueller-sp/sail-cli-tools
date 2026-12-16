# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyjwt", "icecream"]
# ///
"""Create an account in ISC Admins, grant ORG_ADMIN, and send the invitation email.

Uses the SailPoint CLI (`sail api`) exclusively via sailCliRunner.py.
Prompts for the email address if -m is omitted. First name, last name, and
username are derived from the email address (firstname.lastname@example.com).

Examples:
    uv run inviteIscAdmin.py -e example-poc
    uv run inviteIscAdmin.py -e example-poc -m firstname.lastname@example.com
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

from sailCliRunner import SailCliError, parse_sail_json, run_sail, sail_api

SOURCE_DEFAULT = "ISC Admins"
EMAIL_ATTRIBUTE_CANDIDATES = ["e-mail", "email", "mail", "emailAddress"]
EMAIL_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._%+\-]{0,62}[A-Za-z0-9])?"
    r"@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)+$"
)


# --- E-Mail ---------------------------------------------------------------

def domain_can_receive_mail(domain: str) -> bool:
    try:
        result = subprocess.run(
            ["dig", "+short", "MX", domain],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return True
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        socket.getaddrinfo(domain, None)
    except socket.gaierror:
        return False
    return True


def validate_email(email: str) -> str:
    email = email.strip()
    if not EMAIL_RE.fullmatch(email) or ".." in email:
        sys.exit(f"'{email}' ist keine gültige E-Mail-Adresse")
    domain = email.split("@", 1)[1]
    if not domain_can_receive_mail(domain):
        sys.exit(f"Domain '{domain}' nimmt keine E-Mail an (kein MX- und kein A-Eintrag)")
    return email


def prompt_email() -> str:
    return validate_email(input("E-Mail: "))


# --- sail api -------------------------------------------------------------

def sail_post(env: str, endpoint: str, body: Any) -> Any:
    output = run_sail(
        ["api", "post", endpoint, "--body", json.dumps(body, ensure_ascii=False)],
        env_name=env,
    )
    return parse_sail_json(output)


def sail_patch(env: str, endpoint: str, ops: List[Dict[str, Any]]) -> Any:
    output = run_sail(
        [
            "api",
            "patch",
            endpoint,
            "--content-type",
            "application/json-patch+json",
            "--body",
            json.dumps(ops),
        ],
        env_name=env,
    )
    return parse_sail_json(output)


# --- ISC-Abfragen ---------------------------------------------------------

def find_source(env: str, name: str) -> Dict[str, Any]:
    sources = sail_api(
        "get",
        "/v2025/sources",
        env_name=env,
        query={"filters": f'name eq "{name}"', "limit": 10},
    ) or []
    if not sources:
        sys.exit(f"Source '{name}' nicht gefunden in {env}")
    if len(sources) > 1:
        sys.exit(f"Source-Name '{name}' ist nicht eindeutig in {env}: {[s['id'] for s in sources]}")
    return sources[0]


def get_account_schema(env: str, source_id: str) -> Dict[str, Any]:
    schemas = sail_api("get", f"/v2025/sources/{source_id}/schemas", env_name=env) or []
    for schema in schemas:
        if schema.get("name") == "account":
            return schema
    for schema in schemas:
        if (schema.get("nativeObjectType") or "").lower() in ("user", "account"):
            return schema
    sys.exit(f"Kein Account-Schema gefunden, verfügbar: {[s.get('name') for s in schemas]}")


def account_exists(env: str, source_id: str, native_identity: str) -> Optional[Dict[str, Any]]:
    found = sail_api(
        "get",
        "/v2025/accounts",
        env_name=env,
        query={"filters": f'sourceId eq "{source_id}" and nativeIdentity eq "{native_identity}"'},
    ) or []
    return found[0] if found else None


def build_attributes(email: str, schema: Dict[str, Any], lifecycle_state: str = "active",
                     first: Optional[str] = None, last: Optional[str] = None) -> Dict[str, str]:
    names = {a["name"] for a in schema.get("attributes", [])}
    local = email.split("@", 1)[0]
    parts = local.split(".")
    first = first or parts[0].capitalize()
    last = last or (".".join(parts[1:]).capitalize() if len(parts) > 1 else "")

    candidates: Dict[str, str] = {
        schema.get("identityAttribute"): local,
        "name": local,
        "givenName": first,
        "familyName": last,
        "lifecycleState": lifecycle_state,
    }
    email_attr = next((n for n in EMAIL_ATTRIBUTE_CANDIDATES if n in names), None)
    if email_attr:
        candidates[email_attr] = email
    return {k: v for k, v in candidates.items() if k in names and v}


def ensure_account(env: str, source: Dict[str, Any], attributes: Dict[str, str],
                   identity_attribute: str) -> bool:
    native_identity = attributes.get(identity_attribute)
    existing = account_exists(env, source["id"], native_identity)
    if existing:
        identity = (existing.get("identity") or {}).get("name")
        print(f"Account '{native_identity}' existiert bereits (id {existing['id']}, identity={identity})")
        return True

    payload = {"attributes": {**attributes, "sourceId": source["id"]}}
    print("Account-Payload:\n" + json.dumps(payload, indent=2, ensure_ascii=False))
    sail_post(env, "/v3/accounts", payload)

    for _ in range(12):
        time.sleep(5)
        created = account_exists(env, source["id"], native_identity)
        if created:
            print(f"Account angelegt: id={created['id']}")
            return True
    print("Account noch nicht sichtbar.")
    return False


def find_identity(env: str, uid: str, attempts: int = 12, delay: int = 5) -> Optional[Dict[str, Any]]:
    for attempt in range(1, attempts + 1):
        found = sail_api(
            "get",
            "/v2025/identities",
            env_name=env,
            query={"filters": f'uid eq "{uid}"', "limit": 5},
        ) or []
        if found and found[0].get("id"):
            return found[0]
        print(f"Identität '{uid}' noch nicht sichtbar ({attempt}/{attempts})")
        time.sleep(delay)
    return None


def set_org_admin(env: str, identity_id: str, attempts: int = 6, delay: int = 10) -> bool:
    endpoint = f"/v2024/auth-users/{identity_id}"
    ops = [{"op": "replace", "path": "/capabilities", "value": ["ORG_ADMIN"]}]
    for attempt in range(1, attempts + 1):
        try:
            current = sail_api("get", endpoint, env_name=env) or {}
            if "ORG_ADMIN" in (current.get("capabilities") or []):
                print(f"ORG_ADMIN ist gesetzt ({', '.join(current.get('capabilities') or [])})")
                return True
            result = sail_patch(env, endpoint, ops) or {}
            if "ORG_ADMIN" in (result.get("capabilities") or []):
                print("ORG_ADMIN gesetzt")
                return True
            print(f"ORG_ADMIN Versuch {attempt}/{attempts}: unerwartete Antwort")
        except SailCliError as exc:
            print(f"ORG_ADMIN Versuch {attempt}/{attempts}: {exc}")
        time.sleep(delay)
    return False


def send_invite(env: str, identity_id: str) -> bool:
    try:
        sail_post(env, "/v2024/identities/invite", {"ids": [identity_id], "uninvited": False})
    except SailCliError as exc:
        print(f"Einladung fehlgeschlagen: {exc}")
        return False
    print("Einladung gesendet (HTTP 202)")
    return True


# --- main -----------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("-e", "--env", required=True, help="sail environment / tenant name, e.g. example-poc")
    parser.add_argument("-m", "--email", help="email address; prompted interactively if omitted")
    parser.add_argument("-s", "--source", default=SOURCE_DEFAULT)
    parser.add_argument("--first")
    parser.add_argument("--last")
    parser.add_argument("--lifecycle-state", default="active")
    args = parser.parse_args()

    email = validate_email(args.email) if args.email else prompt_email()

    source = find_source(args.env, args.source)
    schema = get_account_schema(args.env, source["id"])
    identity_attribute = schema.get("identityAttribute")
    attributes = build_attributes(email, schema, args.lifecycle_state, args.first, args.last)
    uid = attributes.get(identity_attribute)
    if not uid:
        sys.exit(f"Kein Wert für das Identity-Attribut '{identity_attribute}' ableitbar")

    print(
        f"Tenant: {args.env}\n"
        f"Quelle: {source['name']}\n"
        f"Benutzer: {uid} ({attributes.get('givenName')} {attributes.get('familyName')})\n"
        f"E-Mail: {email}"
    )

    if not ensure_account(args.env, source, attributes, identity_attribute):
        return 1

    identity = find_identity(args.env, uid)
    if not identity:
        print(f"Identität '{uid}' nicht gefunden.")
        return 1
    print(f"Identität: {identity.get('name')} ({identity['id']})")

    if not set_org_admin(args.env, identity["id"]):
        return 1
    if not send_invite(args.env, identity["id"]):
        return 1
    print(f"Einladung an {email} angestoßen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
