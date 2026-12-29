#!/usr/bin/env bash
# Runs the same pipeline that GitHub will run later: test, build, push, deploy.
set -euo pipefail
cd "$(dirname "$0")/.." && source scripts/env.sh
gcloud builds submit . --region="$REGION" --config=cloudbuild.yaml \
  --service-account="projects/$PROJECT_ID/serviceAccounts/$BUILD_SA" \
  --gcs-source-staging-dir="gs://$BUILD_BUCKET/source" \
  --substitutions="SHORT_SHA=manual-$(date +%Y%m%d-%H%M%S)"
