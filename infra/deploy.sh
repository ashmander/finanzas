#!/usr/bin/env bash
# Build → migrate → deploy (spec 004 research R6, R7). Run from a clean `main`:
#
#   infra/deploy.sh                # uses PROJECT_ID / REGION from the environment or gcloud
#
# If the migration job fails, nothing is deployed: the running revision keeps serving.
set -euo pipefail

cd "$(dirname "$0")/.."

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-east1}"
SERVICE=finanzas
REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/finanzas/app"
BUILD_SA="projects/${PROJECT_ID}/serviceAccounts/finanzas-build@${PROJECT_ID}.iam.gserviceaccount.com"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "PROJECT_ID no definido (export PROJECT_ID=... o gcloud config set project ...)" >&2
  exit 1
fi
if [[ "$(git rev-parse --abbrev-ref HEAD)" != "main" ]]; then
  echo "Despliega solo desde main." >&2
  exit 1
fi
if [[ -n "$(git status --porcelain)" ]]; then
  echo "El árbol tiene cambios sin commit: despliega solo lo que está en main." >&2
  exit 1
fi
git fetch -q origin main
if [[ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]]; then
  echo "main local no coincide con origin/main." >&2
  exit 1
fi

TAG="$(git rev-parse --short HEAD)"
IMAGE="${REPO}:${TAG}"

echo "==> Build ${IMAGE}"
gcloud builds submit . \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --config=infra/cloudbuild.yaml \
  --substitutions="_IMAGE=${IMAGE}" \
  --service-account="${BUILD_SA}"

echo "==> Migración"
gcloud run jobs update finanzas-migrate --project="${PROJECT_ID}" --region="${REGION}" --image="${IMAGE}" --quiet
if ! gcloud run jobs execute finanzas-migrate --project="${PROJECT_ID}" --region="${REGION}" --wait; then
  echo "La migración falló: no se despliega. La revisión actual sigue atendiendo." >&2
  exit 1
fi

echo "==> Jobs auxiliares"
for job in finanzas-ops finanzas-backup; do
  gcloud run jobs update "${job}" --project="${PROJECT_ID}" --region="${REGION}" --image="${IMAGE}" --quiet
done

echo "==> Deploy"
PREVIOUS="$(gcloud run services describe "${SERVICE}" --project="${PROJECT_ID}" --region="${REGION}" \
  --format='value(status.latestReadyRevisionName)')"
gcloud run deploy "${SERVICE}" --project="${PROJECT_ID}" --region="${REGION}" --image="${IMAGE}" --quiet

URL="$(gcloud run services describe "${SERVICE}" --project="${PROJECT_ID}" --region="${REGION}" --format='value(status.url)')"
echo
echo "Desplegado ${TAG} en ${URL}"
echo "Rollback: gcloud run services update-traffic ${SERVICE} --region=${REGION} --to-revisions=${PREVIOUS}=100"
