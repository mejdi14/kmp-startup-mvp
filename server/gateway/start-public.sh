#!/bin/sh
# Inside the unprivileged origin only. Accept one 32-byte lowercase hex line.
set -eu
umask 077
secret=/run/secrets/shadow_access
[ "$(wc -c < "$secret")" -eq 33 ]
IFS= read -r key < "$secret"
[ "${#key}" -eq 32 ]
case "$key" in *[!0123456789abcdef]*) exit 1 ;; esac

# Use the shell builtin so the value stays out of process arguments and logs.
printf 'set $origin_key "%s";\n' "$key" > /tmp/access.conf
unset key
exec nginx "$@"
