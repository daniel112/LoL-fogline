#!/bin/sh
# Builds this repo's Docker image and deploys it to Cloud Run: public by default, or behind HTTP basic auth.
#
#   sh scripts/deploy-cloud-run.sh                     # public: anyone with the URL can open it
#   PASSWORD=1 sh scripts/deploy-cloud-run.sh          # password on every path (first run asks for it)
#   GCP_PROJECT=my-project sh scripts/deploy-cloud-run.sh
#
# Settings (environment): GCP_PROJECT (default: c9-hackathon; needs billing), GCP_REGION (us-central1),
# SERVICE (this repo's name), PASSWORD (0), BASIC_AUTH_USER (c9).
# The footer shows the version: v<commit count> · <commit>[-dirty] · <UTC build date>. Extra `docker build` args go after the script name,
# e.g. --build-arg VITE_SOLOQ_URL=https://c9-hackathon-data.web.app
#
# The password lives only in Secret Manager (secret "<service>-password"), never in the image or repo.
# Change it with: printf '%s' 'new-password' | gcloud secrets versions add <service>-password --data-file=-
# then run this script again (Cloud Run reads "latest" when a new revision starts).
set -eu
cd "$(dirname "$0")/.."

SERVICE="${SERVICE:-$(basename "$PWD")}"
PROJECT="${GCP_PROJECT:-c9-hackathon}"
REGION="${GCP_REGION:-us-central1}"
USER_NAME="${BASIC_AUTH_USER:-c9}"
WITH_PASSWORD="${PASSWORD:-0}"
VERSION="v$(git rev-list --count HEAD) · $(git rev-parse --short HEAD)$(git diff --quiet HEAD -- web Dockerfile docker || echo -dirty) · $(date -u +%Y-%m-%d)"
REPO=web
SECRET="$SERVICE-password"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$REPO/$SERVICE:$(date +%Y%m%d-%H%M%S)"

echo "Deploying $SERVICE $VERSION to Cloud Run in $PROJECT ($REGION), password: $([ "$WITH_PASSWORD" = 1 ] && echo on || echo off)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com --project "$PROJECT"

gcloud artifacts repositories describe "$REPO" --location "$REGION" --project "$PROJECT" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$REPO" --repository-format docker --location "$REGION" --project "$PROJECT"
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet

if [ "$WITH_PASSWORD" = 1 ]; then
if ! gcloud secrets describe "$SECRET" --project "$PROJECT" >/dev/null 2>&1; then
  printf 'Password for the %s site (user "%s"): ' "$SERVICE" "$USER_NAME"
  stty -echo; read -r PASSWORD; stty echo; echo
  [ -n "$PASSWORD" ] || { echo "Empty password, stopping." >&2; exit 1; }
  printf '%s' "$PASSWORD" | gcloud secrets create "$SECRET" --data-file=- --project "$PROJECT"
  unset PASSWORD
fi
# Cloud Run runs as the default compute service account unless told otherwise; let it read the secret.
NUMBER="$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')"
gcloud secrets add-iam-policy-binding "$SECRET" --project "$PROJECT" --quiet \
  --member "serviceAccount:$NUMBER-compute@developer.gserviceaccount.com" \
  --role roles/secretmanager.secretAccessor >/dev/null
fi

docker build --platform linux/amd64 --build-arg "APP_VERSION=$VERSION" -t "$IMAGE" "$@" .
docker push "$IMAGE"

# --allow-unauthenticated lets browsers reach nginx; with PASSWORD=1 nginx then asks for the password on every path.
if [ "$WITH_PASSWORD" = 1 ]; then
  AUTH_FLAGS="--set-env-vars BASIC_AUTH_USER=$USER_NAME --set-secrets BASIC_AUTH_PASSWORD=$SECRET:latest"
else
  AUTH_FLAGS="--set-env-vars PUBLIC=1 --clear-secrets"
fi
# shellcheck disable=SC2086
gcloud run deploy "$SERVICE" --project "$PROJECT" --region "$REGION" --image "$IMAGE" \
  --port 80 --allow-unauthenticated --memory 256Mi --max-instances 3 $AUTH_FLAGS

URL="$(gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" --format 'value(status.url)')"
if [ "$WITH_PASSWORD" = 1 ]; then echo "Done. Sign in as \"$USER_NAME\" at: $URL"; else echo "Done (public): $URL"; fi
