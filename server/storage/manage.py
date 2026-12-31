"""Install or stop only the private Storage service, from the Supabase host."""

import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = "shadow-studio-storage"
DB = "shadow-studio-supabase-db-1"
HOST, PORT = "127.0.0.1", 18766
BUCKET = {
    "id": "mobile-assets",
    "name": "mobile-assets",
    "public": True,
    "file_size_limit": 50_000_000,
    "allowed_mime_types": [
        "application/json", "audio/mpeg", "image/png", "model/gltf-binary", "model/vnd.usdz+zip",
    ],
}
COMPOSE = ["compose", "--env-file", ".env", "-p", NAME, "-f", "storage/compose.yaml"]


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def docker(*args, sql=None):
    # Keep expanded secrets and Docker diagnostics out of deployment transcripts.
    result = subprocess.run(
        ["docker", *args], input=sql, cwd=ROOT, capture_output=True, text=True,
    )
    require(result.returncode == 0, f"Docker {args[0]} failed. Check service status privately.")
    return result.stdout.strip()


def metadata(sql):
    return docker(
        "exec", "-i", DB, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
        "-U", "postgres", "-d", "postgres", sql="BEGIN READ ONLY;\n" + sql + "\nCOMMIT;",
    )


def check_access():
    state = metadata("""
        SELECT CASE
          WHEN EXISTS (SELECT FROM pg_policies
                       WHERE schemaname = 'storage' AND tablename IN ('buckets', 'objects'))
            THEN 'policies'
          WHEN EXISTS (SELECT FROM pg_roles
                       WHERE rolname IN ('anon', 'authenticated') AND (rolsuper OR rolbypassrls))
            THEN 'privileged clients'
          WHEN NOT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'storage')
            THEN 'empty'
          WHEN (SELECT count(*) FROM pg_tables
                WHERE schemaname = 'storage' AND tablename IN ('buckets', 'objects')
                  AND rowsecurity) = 2
            THEN 'protected'
          ELSE 'incomplete schema or missing RLS'
        END;
    """)
    require(state in ("empty", "protected"), f"Storage access review required ({state}).")
    return state


def bucket_exists():
    raw = metadata("""
        SELECT json_build_object('id', id, 'name', name, 'public', public,
                                 'file_size_limit', file_size_limit,
                                 'allowed_mime_types', allowed_mime_types)
          FROM storage.buckets WHERE id = 'mobile-assets' OR name = 'mobile-assets';
    """)
    if not raw:
        return False
    info = json.loads(raw)
    info["allowed_mime_types"] = sorted(info["allowed_mime_types"] or [])
    require(info == {**BUCKET, "allowed_mime_types": sorted(BUCKET["allowed_mime_types"])},
            "Conflicting mobile-assets bucket. Left unchanged.")
    return True


def create_bucket():
    # The JWT stays on the server and never appears in process arguments.
    key = re.search(r"^SERVICE_ROLE_KEY=([A-Za-z0-9._-]+)$", (ROOT / ".env").read_text(), re.M)
    require(key, "Expected a plain operator JWT in the private environment file.")
    conn = http.client.HTTPConnection(HOST, PORT, timeout=30)
    try:
        conn.request("POST", "/bucket", body=json.dumps(BUCKET), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + key[1],
        })
        status = conn.getresponse().status
        require(200 <= status < 300, f"Bucket provisioning returned HTTP {status}.")
    except (OSError, http.client.HTTPException):
        raise SystemExit("Bucket provisioning interrupted. Inspect metadata before retrying.") from None
    finally:
        conn.close()


def check_service():
    health = docker("inspect", "-f", "{{.State.Health.Status}}", NAME)
    require(health == "healthy", f"Storage health is {health}.")
    require(docker("port", NAME, "5000/tcp") == f"{HOST}:{PORT}", "Unexpected Storage listener.")
    print(f"{NAME} healthy on {HOST}:{PORT}")


def main(action):
    # Compose gives ambient variables precedence over --env-file.
    for name in ("ANON_KEY", "SERVICE_ROLE_KEY", "JWT_SECRET", "POSTGRES_PASSWORD"):
        os.environ.pop(name, None)
    require("name=rootless" in docker("info", "-f", "{{json .SecurityOptions}}"),
            "Select the stack owner's rootless Docker context.")
    if action == "rollback":
        docker(*COMPOSE, "stop", "storage")
        print("Storage stopped. Database, bucket and object volume retained.")
        return
    if action == "deploy":
        docker(*COMPOSE, "config", "--quiet")
        require(docker("inspect", "-f", "{{.State.Health.Status}}", DB) == "healthy",
                "Existing Supabase database must be healthy.")
        if check_access() == "protected":
            bucket_exists()
        docker(*COMPOSE, "up", "-d", "--no-deps", "--wait", "--wait-timeout", "180", "storage")
    check_service()
    require(check_access() == "protected", "Storage RLS missing.")
    if action == "deploy" and not bucket_exists():
        create_bucket()
    require(bucket_exists(), "Bucket missing.")
    print("mobile-assets public, size and MIME limits match, buckets and objects have RLS and no policies.")


if __name__ == "__main__":
    require(len(sys.argv) == 2 and sys.argv[1] in ("deploy", "status", "rollback"),
            "Usage: python3 storage/manage.py deploy|status|rollback")
    main(sys.argv[1])
