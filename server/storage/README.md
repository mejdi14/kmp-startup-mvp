# Private Supabase Storage

This add-on serves the reviewed mobile Theatre library. It runs in its own rootless Compose project next to the existing Supabase deployment. Only the Storage container joins both the existing internal database network and the new access network. The existing gateway, Auth and PostgREST configuration stay unchanged.

## Install or resume

Use the stack owner's local Docker context over SSH. The existing project must be named `shadow-studio-supabase`, with its healthy Postgres service on the internal default network as `db`. The add-on uses the existing `supabase_storage_admin` role, a URL-safe database password and the project's legacy JWT settings from its private `.env`. Keep that file owner-only. Never print it, expanded Compose configuration, full Docker inspections or raw logs.

Copy only `compose.yaml`, `manage.py` and this README into a private `storage/` subdirectory of the active deployment. Keep any previous version privately for rollback. Run these commands on the server from the deployment root.

```sh
python3 storage/manage.py deploy
python3 storage/manage.py status
```

The manager checks the database, uses the pinned Storage image and starts only the add-on. Storage initializes its own schema on first startup. Never rerun application migrations, bootstrap scripts or the upstream sample stack. The manager refuses conflicting bucket settings, policies on buckets or objects, privileged client roles and missing RLS. It creates a missing bucket through the Storage API. Fix any reported conflict before retrying. An interrupted provision can be resumed with the same command.

The persistent object volume is `shadow-studio-storage_files` at `/var/lib/storage`. Keep it together with the database, private settings and the same tenant and backend identifiers. Coordinate backups of both the database and volume with publishing paused. The container restarts automatically unless explicitly stopped. Start the base stack before resuming Storage after maintenance.

## Operator publishing

Connect by SSH with host verification and run the publisher **on the server**. Use only approved release assets. Never upload user imports, recordings or private scripts. Serialize publishers and run `status` first.

- Use a direct HTTP connection to `127.0.0.1:18766`. Do not follow redirects or use a proxy. All paths below are native Storage paths.
- Read only the `SERVICE_ROLE_KEY` entry from the deployment root's private `.env` in the server process. Use it as a bearer token in the `Authorization` header for `GET /bucket/mobile-assets` and `POST /object/mobile-assets/<key>`. Never put it in command arguments, output, client builds, files transferred to the workstation or public requests. It has project-wide service privileges.
- The bucket accepts up to 50,000,000 bytes per file. Use `application/json`, `audio/mpeg`, `image/png`, `model/gltf-binary` or `model/vnd.usdz+zip`. Upload immutable objects under `v1/objects/` with overwrite disabled. Check each through an anonymous public GET and publish `v1/manifest.json` last with upsert and immediate revalidation.
- Public URLs allow downloads by known path. Leave both tables under RLS without client policies. A general SELECT policy could permit listing. See [Supabase bucket access](https://supabase.com/docs/guides/storage/buckets/fundamentals).

## Read-only proxy

A container proxy can join the external Docker network `shadow-studio-storage_access` and forward to `http://shadow-studio-storage:5000`. Keep the proxy off the database network for this route. A host proxy uses `http://127.0.0.1:18766`. Allow only GET for these literal or anchored paths and strip exactly `/storage/v1` before forwarding.

```text
/storage/v1/object/public/mobile-assets/v1/manifest.json
^/storage/v1/object/public/mobile-assets/v1/objects/[0-9a-f]{64}\.(json|mp3|png|glb|usdz)$
```

Discard credentials, cookies and client-supplied forwarding headers. Reject other methods, paths, encoded separators and traversal. Keep administrative and listing routes private.

## Rollback

Pause publishing and remove the public route first. From the deployment root run `python3 storage/manage.py rollback`. This stops only Storage. It retains the bucket, schema, volume and networks. Never delete volumes, reset the database or edit object metadata directly. To resume, restore the compatible deployment files if needed and run `deploy`. For a content rollback, republish the previously reviewed manifest after confirming its objects are still present.
