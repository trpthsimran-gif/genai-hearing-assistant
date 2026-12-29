#!/usr/bin/env bash
# Deletes what this project created, INCLUDING all transcripts and case results.
set -euo pipefail
cd "$(dirname "$0")/.." && source scripts/env.sh
read -r -p "This cannot be undone. Type the project id ($PROJECT_ID) to delete: " answer
[ "$answer" = "$PROJECT_ID" ] || { echo "Cancelled."; exit 1; }
set +e   # keep going if something is already gone
gcloud builds triggers delete hearing-main --region="$REGION" --quiet
gcloud eventarc triggers delete hearing-upload --location="$REGION" --quiet
gcloud run services delete hearing-worker --region="$REGION" --quiet
gcloud run services delete hearing-api --region="$REGION" --quiet
gcloud artifacts repositories delete "$REPO" --location="$REGION" --quiet
gcloud storage rm --recursive "gs://$BUCKET" "gs://$BUILD_BUCKET"
gcloud firestore bulk-delete --collection-ids=cases,regulations --quiet
for sa in "$WORKER_SA" "$API_SA" "$TRIGGER_SA" "$BUILD_SA"; do
  gcloud iam service-accounts delete "$sa" --quiet
done
echo "Done. Check the console once to be sure nothing is left."
