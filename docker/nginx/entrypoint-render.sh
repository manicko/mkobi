#!/bin/sh
# Render the edge configuration before nginx starts.
#
# The mounted /etc/nginx/nginx.conf is a template, not the final config: it
# carries the upload-ceiling placeholder and the TLS placeholders so their
# values resolve from the environment at container start. The rendered result is
# written to /tmp (a tmpfs on the service) because the root filesystem is
# read-only and the image-layer config path is not writable; nginx is started
# with `-c /tmp/nginx.conf` and the stock image's own entrypoint is then handed
# control with the original arguments.
#
# Only the declared placeholders are substituted, so nginx's own runtime
# variables ($uri, $host, $request_uri, ...) survive rendering verbatim.
set -eu

TEMPLATE=/etc/nginx/nginx.conf.template
RENDERED=/tmp/nginx.conf

# Defaults are safe for the shipped production edge. The values are exported so
# envsubst (which reads the process environment, not shell-local variables) sees
# the resolved defaults even when the variable was unset.
export NGINX_CLIENT_MAX_BODY_SIZE="${NGINX_CLIENT_MAX_BODY_SIZE:-}"
export NGINX_TLS_ENABLED="${NGINX_TLS_ENABLED:-true}"
export NGINX_TLS_CERTIFICATE="${NGINX_TLS_CERTIFICATE:-}"
export NGINX_TLS_CERTIFICATE_KEY="${NGINX_TLS_CERTIFICATE_KEY:-}"
export NGINX_PUBLIC_HOST="${NGINX_PUBLIC_HOST:-localhost}"

# Fail fast, before nginx parses the configuration, with an actionable and
# secret-free diagnostic. The messages name the missing input and the read-only
# mount it expects; they never read or echo certificate or private-key contents.
fail() {
    printf 'edge startup refused: %s\n' "$1" >&2
    exit 1
}

# The production edge always terminates TLS. A plaintext production ingress is
# not a supported mode: it would let a session-bearing request cross the wire
# unencrypted and contradicts the secure refresh-cookie contract. Development
# runs no nginx at all.
case "$NGINX_TLS_ENABLED" in
    true) ;;
    *)
        fail "NGINX_TLS_ENABLED='${NGINX_TLS_ENABLED}' but the production edge always terminates TLS; serve plain HTTP with the development tier (no nginx) instead"
        ;;
esac

[ -n "$NGINX_TLS_CERTIFICATE" ] || fail "NGINX_TLS_CERTIFICATE is empty; mount the certificate read-only and set its container path"
[ -n "$NGINX_TLS_CERTIFICATE_KEY" ] || fail "NGINX_TLS_CERTIFICATE_KEY is empty; mount the private key read-only and set its container path"

for pair in "NGINX_TLS_CERTIFICATE:${NGINX_TLS_CERTIFICATE}" "NGINX_TLS_CERTIFICATE_KEY:${NGINX_TLS_CERTIFICATE_KEY}"; do
    variable=${pair%%:*}
    path=${pair#*:}
    [ -f "$path" ] || fail "${variable} path ${path} is absent; mount it read-only as a regular file"
    [ -r "$path" ] || fail "${variable} path ${path} is not readable by the edge process"
done

envsubst '${NGINX_CLIENT_MAX_BODY_SIZE} ${NGINX_TLS_CERTIFICATE} ${NGINX_TLS_CERTIFICATE_KEY} ${NGINX_PUBLIC_HOST}' \
    < "$TEMPLATE" > "$RENDERED"

exec /docker-entrypoint.sh "$@"
