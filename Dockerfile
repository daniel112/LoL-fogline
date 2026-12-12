# fogline web app as a static site, public or behind a password (HTTP basic auth on every path).
# Bakes in the GRID-derived export from `fogline web-export` (web/public/data/, git-ignored), so run
# that first on the machine that builds the image.
#
#   docker build -t fogline .
#   docker run --rm -p 8080:80 -e PUBLIC=1 fogline                 → http://localhost:8080, no password
#   docker run --rm -p 8080:80 -e BASIC_AUTH_PASSWORD=… fogline   → same, user "c9" (BASIC_AUTH_USER)
#
# The container won't start with neither set (docker/40-basic-auth.sh).
# Deploy: scripts/deploy-cloud-run.sh.

# The build output is static, so build natively even when the image targets another platform.
FROM --platform=$BUILDPLATFORM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
COPY web/package.json web/
RUN npm ci --no-audit --no-fund
COPY web/ web/
RUN test -f web/public/data/teams.json || (echo "web/public/data/teams.json is missing: run fogline web-export first" && exit 1)
ENV VITE_DATA_SOURCE=json
# Footer version, from scripts/deploy-cloud-run.sh (the build context has no .git).
ARG APP_VERSION=unknown
ENV VITE_APP_VERSION=$APP_VERSION
RUN npm run build

FROM nginx:1.29-alpine
RUN apk add --no-cache openssl
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 docker/40-basic-auth.sh /docker-entrypoint.d/40-basic-auth.sh
COPY --from=build /app/web/dist /usr/share/nginx/html
EXPOSE 80
