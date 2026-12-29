#!/usr/bin/env bash
# Connects the bucket to the worker: new file -> event -> worker runs.
set -euo pipefail
cd "$(dirname "$0")/.." && source scripts/env.sh
gcloud run services add-iam-policy-binding hearing-worker --region="$REGION" \
  --member="serviceAccount:$TRIGGER_SA" --role=roles/run.invoker >/dev/null

if gcloud eventarc triggers describe hearing-upload --location="$REGION" >/dev/null 2>&1; then
  echo "The trigger already exists."; exit 0
fi
# In a new project the first try often fails, because permissions need a few minutes.
for try in 1 2 3 4 5 6; do
  if gcloud eventarc triggers create hearing-upload --location="$REGION" \
      --destination-run-service=hearing-worker --destination-run-region="$REGION" \
      --event-filters="type=google.cloud.storage.object.v1.finalized" \
      --event-filters="bucket=$BUCKET" --service-account="$TRIGGER_SA"; then
    echo "Trigger created. Wait about 2 minutes before the first upload."; exit 0
  fi
  echo "Try $try failed. Waiting 60 seconds..."; sleep 60
done
echo "The trigger could not be created. Read the last error above."; exit 1
