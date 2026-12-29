#!/usr/bin/env bash
# After this, every push to the main branch tests and deploys by itself.
# Usage: scripts/4_github_trigger.sh CONNECTION_NAME LINKED_REPOSITORY_NAME
set -euo pipefail
CONNECTION="${1:?Give the connection name}"; LINKED_REPO="${2:?Give the linked repository name}"
cd "$(dirname "$0")/.." && source scripts/env.sh
gcloud builds triggers create github --name=hearing-main --region="$REGION" \
  --repository="projects/$PROJECT_ID/locations/$REGION/connections/$CONNECTION/repositories/$LINKED_REPO" \
  --branch-pattern='^main$' --build-config=cloudbuild.yaml \
  --service-account="projects/$PROJECT_ID/serviceAccounts/$BUILD_SA"
