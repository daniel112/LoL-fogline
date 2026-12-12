#!/bin/sh
# Turns HTTP basic auth on or off when the container starts, by writing /etc/nginx/auth.inc
# (included by nginx.conf on every path).
#   BASIC_AUTH_PASSWORD set  → password on every path (user BASIC_AUTH_USER, default "c9");
#                              the password never lives in the image or the repo.
#   PUBLIC=1                 → no password: anyone with the URL can open the site.
# Fails closed: with neither set, the container refuses to start rather than serve the site open by accident.
set -eu
if [ -n "${BASIC_AUTH_PASSWORD:-}" ]; then
  printf '%s:%s\n' "${BASIC_AUTH_USER:-c9}" "$(printf '%s' "$BASIC_AUTH_PASSWORD" | openssl passwd -apr1 -stdin)" > /etc/nginx/.htpasswd
  chmod 644 /etc/nginx/.htpasswd
  printf 'auth_basic "fogline";\nauth_basic_user_file /etc/nginx/.htpasswd;\n' > /etc/nginx/auth.inc
  echo "basic-auth: password on, user ${BASIC_AUTH_USER:-c9}"
elif [ "${PUBLIC:-}" = "1" ]; then
  : > /etc/nginx/auth.inc
  echo "basic-auth: PUBLIC=1, serving without a password"
else
  echo "basic-auth: set BASIC_AUTH_PASSWORD, or PUBLIC=1 to serve without a password; refusing to start" >&2
  exit 1
fi
