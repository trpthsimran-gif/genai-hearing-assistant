#!/usr/bin/env bash
# Lets Cloud Build run the exam: call Gemini, and READ the rules in Firestore.
set -euo pipefail
cd "$(dirname "$0")/.." && source scripts/env.sh
for role in roles/aiplatform.user roles/datastore.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$BUILD_SA" \
    --role="$role" --condition=None --quiet >/dev/null
  echo "$BUILD_SA -> $role"
done
echo "Done. Wait about 2 minutes before the next deploy."
