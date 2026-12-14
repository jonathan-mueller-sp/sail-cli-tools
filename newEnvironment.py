import json
import requests
import jwt
from jwt import PyJWTError
import argparse
import subprocess
import sys
from typing import Optional
from icecream import ic
import datetime
from pathlib import Path
from urllib.parse import urlparse


# python3 ~/repositorys/idnfiles/newEnvironment.py -e="postman vsc"
parser = argparse.ArgumentParser(
    prog="entitlementRequest.py",
    description="Imports details for Entitlements. SailPoint Identity Security Cloud Tennant.",
    epilog="(c)2025, SailPoint, Solution Engineering",
)
parser.add_argument(
    "-f",
    "--file",
    type=str,
    help="String: - JSON File with Access Request Submitted ETS Trigger Output",
)
parser.add_argument(
    "-t",
    "--table",
    type=str,
    default=0,
    help="String: - Which Table to use from Excel File",
)
parser.add_argument(
    "-e",
    "--env",
    type=str,
    default=".env.dev",
    help="String: -Which environment file to use (Credentials, Tennant, OrgName)",
)
parser.add_argument(
    "-d",
    "--debug",
    type=bool,
    default=False,
    help="Boolen: true/false - Print debug information",
)
parser.add_argument(
    "--token-file",
    type=str,
    help="File containing the access token (JWT, 'Bearer …' or JSON)",
)



# try:
#     # Decode the JWT
#     decodedToken = jwt.decode(idn_Access_Token, options={"verify_signature": False})
#     expDayTime = datetime.datetime.fromtimestamp(decodedToken.get("exp"))
#     ic(f"The token is valid until {expDayTime}.")
# except PyJWTError as e:
#     print("Token is invalid:", e)
    

# idn_OrgID=jwt.decode(idn_Access_Token, options={"verify_signature": False}).get('org')
# username=jwt.decode(idn_Access_Token, options={"verify_signature": False}).get('user_name')


# domain = "identitynow-demo"
# # domain = "identitynow"
# baseUrl=f'https://{idn_OrgID}.api.{domain}.com'



# Initialize variables globally to prevent NameErrors if parsing fails
idn_OrgID = None
username = None
domain = None
baseUrl = None
expDayTime = None
idn_Access_Token = None


requestHeaders = {}


import datetime
import jwt
import json
from jwt.exceptions import PyJWTError
from urllib.parse import urlparse
from typing import Dict, Any, Optional

# 1. Global initialization of your variables
idn_OrgID = None
username = None
domain = None
baseUrl = None
expDayTime = None


def _json_object_complete(text: str) -> bool:
    """True once a top-level JSON object is closed, ignoring braces inside strings."""
    depth = 0
    in_string = False
    escape = False
    started = False
    for ch in text:
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
            started = True
        elif ch == "}":
            depth -= 1
            if started and depth == 0:
                return True
    return False


def strip_bearer(text: str) -> str:
    stripped = text.strip()
    if stripped.lower().startswith("bearer "):
        return stripped[7:].strip()
    return stripped


def token_input_complete(text: str) -> bool:
    raw = text.strip()
    if not raw:
        return False
    if raw.startswith("{"):
        return _json_object_complete(raw)
    token = strip_bearer(raw)
    if any(ch.isspace() for ch in token):
        return False
    parts = token.split(".")
    return len(parts) == 3 and all(parts)


def read_clipboard() -> str:
    try:
        result = subprocess.run(["pbpaste"], capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def read_access_token(token_file: Optional[str] = None) -> str:
    """
    Terminal input on macOS is limited to 1024 bytes per line (MAX_CANON),
    which truncates ISC JWTs. Read from a file, piped stdin, or the clipboard.
    """
    if token_file:
        with open(token_file, encoding="utf-8") as f:
            return f.read().strip()

    if not sys.stdin.isatty():
        return sys.stdin.read().strip()

    input("Access token (JWT, 'Bearer …' oder JSON) kopieren, dann Enter drücken …")
    text = read_clipboard()
    if token_input_complete(text):
        return text
    if text:
        print("Zwischenablage enthält keinen vollständigen Token.")
        return text

    print("Zwischenablage leer – bitte Token einfügen (max. 1024 Zeichen pro Zeile):")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if not lines and not line.strip():
            continue
        lines.append(line)
        text = "\n".join(lines)
        if token_input_complete(text):
            return text.strip()
        if not line.strip():
            return "\n".join(lines[:-1]).strip()
    return "\n".join(lines).strip()


def decode_identity_token(token_input: str) -> Optional[Dict[str, Any]]:
    """
    Parses a JSON input, extracts the JWT from the 'accessToken' key,
    decodes its header and payload, and returns the extracted data.
    """
    try:
        # --- Step 1: Parse the JSON input and extract the JWT string ---
        try:
            token_data_json = json.loads(token_input)
            # Ensure the parsed data is a dictionary and has the 'accessToken' key
            if isinstance(token_data_json, dict) and 'accessToken' in token_data_json:
                jwt_string = strip_bearer(str(token_data_json['accessToken']))
            else:
                 # Fallback if the input is just the raw token string
                jwt_string = strip_bearer(token_input)
        except json.JSONDecodeError:
            # If it's not a valid JSON, assume it's the raw token string itself.
            jwt_string = strip_bearer(token_input)

        # --- Step 2: Read the Header from the JWT string to get 'jku' ---
        header = jwt.get_unverified_header(jwt_string)
        jku_url = header.get('jku', '')

        # --- Step 3: Decode the Payload from the JWT string ---
        payload = jwt.decode(
            jwt_string,
            options={"verify_signature": False, "verify_exp": False}
        )

        # --- Step 4: Process data from both Header and Payload ---
        org_id = payload.get('org')
        user = payload.get('user_name')
        expiration_timestamp = payload.get("exp")

        final_baseUrl = None
        final_domain = None

        if jku_url:
            parsed_url = urlparse(jku_url)
            final_baseUrl = f"{parsed_url.scheme}://{parsed_url.netloc}"
            
            hostname = parsed_url.netloc
            if ".api." in hostname:
                final_domain = hostname.split(".api.")[-1]
            else:
                final_domain = hostname

        # --- Step 5: Return all extracted data ---
        return {
            "baseUrl": final_baseUrl,
            "domain": final_domain,
            "org": org_id,
            "username": user,
            "jwt_string" : jwt_string,
            "expiration": datetime.datetime.fromtimestamp(expiration_timestamp) if expiration_timestamp else None
        }

    except PyJWTError as e:
        print(f"Error: Token is malformed and could not be decoded: {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return None

def setPersonalAccessTokenClient(name):
    url = baseUrl + "/personal-access-tokens/v1"
    ic(url)
    scope = ["sp:scopes:all"]
    data = {}
    data["name"] = f'{name} @ {idn_OrgID}'
    data["scope"] = scope
    data["userAwareTokenNeverExpires"] = True
    data["accessTokenValiditySeconds"] = 36900
    data["expirationDate"] = None
    data["integrationId"] = None
    # data["expirationDate"] = "2026-11-21"
    payload = json.dumps(data)
    ic(payload)
    try:
        response = requests.request(
            "POST", url, headers=requestHeaders, data=payload, timeout=60
        )
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f'could not create PersonalAccessTokenClient for {username} Error {e}')
        return 0
    
def getPostmanEnvironmentJson(newClient):
     myJsonObj={}
     myJsonObj["name"] = idn_OrgID
     myJsonObj["_postman_variable_scope"] = "environment"
     myJsonObjValues = []
     myJsonObjValues.append(getValueObj(key="clientId",value=newClient["id"],type="default"))
     myJsonObjValues.append(getValueObj(key="clientSecret",value=newClient["secret"],type="secret"))
     myJsonObjValues.append(getValueObj(key="tenant",value=idn_OrgID,type="default"))
     myJsonObjValues.append(getValueObj(key="domain",value=domain,type="default"))
     myJsonObjValues.append(getValueObj(key="accessToken",value="",type="default"))
     myJsonObjValues.append(getValueObj(key="tokenExpTime",value="",type="default"))
     myJsonObj["values"] = myJsonObjValues
     return myJsonObj
     
def getValueObj(key, value, type, enabled=True):
     myValueObj={}
     myValueObj["key"] = key
     myValueObj["value"] = value
     myValueObj["type"] = type
     myValueObj["enabled"] = enabled
     return myValueObj

def main():
    global idn_OrgID, username, domain, baseUrl, expDayTime
    args = parser.parse_args()
    inputAccessToken = read_access_token(args.token_file)
    token_data = decode_identity_token(inputAccessToken)
    if token_data:
        # 3. Override the global variables with the extracted dictionary values
        idn_OrgID = token_data.get('org')
        username = token_data.get('username')
        domain = token_data.get('domain')
        baseUrl = token_data.get('baseUrl')
        expDayTime = token_data.get('expiration')
        idn_Access_Token = token_data.get('jwt_string')

        print("--- Global Variables Successfully Updated inside main() ---")
        print(f"Global baseUrl:    {baseUrl}")
        print(f"Global domain:     {domain}")
        print(f"Global idn_OrgID:  {idn_OrgID}")
        print(f"Global username:   {username}")
        print(f"Global expiration: {expDayTime}")
        print("JWT received.")

    else:
        print("Failed to update global variables due to decoding error.")
        return

    requestHeaders["Content-Type"] = "application/json"
    requestHeaders["Accept"] = "application/json"
    requestHeaders["X-SailPoint-Experimental"] = "True"
    requestHeaders["Authorization"] = "Bearer " + idn_Access_Token
    # Create a Postman Environment File
    
    myNewClient=setPersonalAccessTokenClient("Postman")
    ic(myNewClient)
    myFileContent=getPostmanEnvironmentJson(myNewClient)
    ic(myFileContent)
    myFileName=f'{idn_OrgID}.postman_environment.json'
    with open(myFileName, "w") as json_data:
            json.dump(myFileContent, json_data)
    # Create a Python Environment File
    myNewClient=setPersonalAccessTokenClient("SailCLI")
    ic(myNewClient)
    if myNewClient:
        myNewClient["baseUrl"] = baseUrl
        myFileName=f'.env.{idn_OrgID}'
        with open(myFileName, "w") as json_data:
                json.dump(myNewClient, json_data, indent=4)
        print(
            "Next: apply tenant base settings (session, timezone, access-request, ISC Admins group):"
        )
        print(
            f'python3 ~/repositorys/idnfiles/applyBaseSettings.py -e="{myFileName}" --all'
        )
        print("Add --execute to write changes. Source 'ISC Admins' must exist first.")
        sail_cli = Path(__file__).resolve().parent / "newSailCli.py"
        print(f"sail CLI: {sail_cli.name} {idn_OrgID} --execute")
        subprocess.run([sys.executable, str(sail_cli), idn_OrgID, "--execute"], check=True)


if __name__ == "__main__":
    main()  