"""Resolve a dedicated service into a local config or deliver its tunnel token over SSH."""
import argparse
import http.client
import json
import os
from pathlib import Path
import subprocess


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def wrangler(*args):
    return subprocess.check_output(
        ["node", os.environ["WRANGLER_JS"], *args], text=True,
        env={**os.environ, "WRANGLER_SEND_METRICS": "false", "WRANGLER_WRITE_LOGS": "false",
             "WRANGLER_HIDE_BANNER": "true", "DO_NOT_TRACK": "1"},
    ).strip()


def get(path):
    connection = http.client.HTTPSConnection("api.cloudflare.com", timeout=30)
    try:
        connection.request("GET", f"/client/v4/accounts/{account}{path}",
                           headers={"Authorization": f"Bearer {credential}"})
        response = connection.getresponse()
        require(response.status == 200, f"Cloudflare management request failed ({response.status}).")
        data = json.load(response)
        require(data["success"], "Cloudflare management request failed.")
        require((data.get("result_info") or {}).get("total_pages", 1) <= 1,
                "Review all pages of resources before selecting a service.")
        return data["result"]
    finally:
        connection.close()


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("public_host", help="Expected shado hostname without scheme or path")
parser.add_argument("--stage-token", metavar="SSH_ALIAS", help="Deliver only the tunnel token")
args = parser.parse_args()
os.umask(0o077)
os.chdir(Path(__file__).resolve().parent)
profile = json.loads(wrangler("whoami", "--json"))
require(profile["loggedIn"] and len(profile["accounts"]) == 1, "Select a single Wrangler account.")
account = profile["accounts"][0]["id"]
credential = wrangler("auth", "token")
subdomain = get("/workers/subdomain")["subdomain"]
require(args.public_host == f"shado.{subdomain}.workers.dev", "Unexpected Workers hostname.")

tunnels = get("/cfd_tunnel?is_deleted=false&name=shado-mobile")
require(len(tunnels) == 1 and tunnels[0]["name"] == "shado-mobile"
        and tunnels[0]["config_src"] == "cloudflare", "Check the dedicated remote tunnel.")
tunnel = tunnels[0]["id"]
config = get(f"/cfd_tunnel/{tunnel}/configurations")["config"] or {}
require(not config.get("ingress"), "Unexpected tunnel ingress rules.")
services = [s for s in get("/connectivity/directory/services") if s["name"] == "shado-origin"]
require(len(services) == 1, "Expected one shado-origin service.")
service = services[0]
host = service["host"]
require(service["type"] == "http" and service["http_port"] == 8080 and not service["https_port"]
        and host["hostname"] == "shadow-public-origin" and not host.get("network")
        and not host.get("ipv4") and not host.get("ipv6")
        and host["resolver_network"] == {"tunnel_id": tunnel}, "Unexpected VPC service target.")

if args.stage_token:
    token = get(f"/cfd_tunnel/{tunnel}/token")
    require(isinstance(token, str) and token and not any(c.isspace() for c in token),
            "Missing or malformed tunnel token.")
    subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                    "--", args.stage_token, """
        set -eu
        umask 077
        cd "$HOME/shado-edge"
        [ "$(pwd -P)" = "$HOME/shado-edge" ]
        [ "$(stat -c '%u:%a' .)" = "$(id -u):700" ]
        mkdir -p tokens
        [ ! -L tokens ] && [ "$(stat -c '%u:%a' tokens)" = "$(id -u):700" ] || exit 1
        file=$(mktemp tokens/token-XXXXXXXX)
        cat > "$file"
        [ -s "$file" ]
        chmod 440 "$file"
        echo "TOKEN_ID=${file##*/}"
    """], input=token.encode("ascii"), check=True)
else:
    local = json.loads(Path("wrangler.template.json").read_text())
    local["account_id"] = account
    local["vars"]["PUBLIC_HOST"] = args.public_host
    local["vpc_services"][0]["service_id"] = service["service_id"]
    with open("wrangler.local.json", "x") as output:
        json.dump(local, output, indent=2)
        output.write("\n")
