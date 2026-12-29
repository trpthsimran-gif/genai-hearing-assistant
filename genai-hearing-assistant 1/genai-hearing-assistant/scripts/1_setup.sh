#!/usr/bin/env bash
# Creates the cloud resources. Safe to run again: things that exist are skipped.
set -euo pipefail
cd "$(dirname "$0")/.." && source scripts/env.sh
echo "Project: $PROJECT_ID   Region: $REGION"

echo "== 1. Turn on the Google services"
gcloud services enable run.googleapis.com eventarc.googleapis.com pubsub.googleapis.com \
  storage.googleapis.com firestore.googleapis.com aiplatform.googleapis.com \
  cloudbuild.googleapis.com artifactregistry.googleapis.com iam.googleapis.com logging.googleapis.com

echo "== 2. Buckets: one for transcripts, one for build source code"
for b in "$BUCKET" "$BUILD_BUCKET"; do
  gcloud storage buckets describe "gs://$b" >/dev/null 2>&1 || \
    gcloud storage buckets create "gs://$b" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
done

echo "== 3. Firestore database and its vector index"
gcloud firestore databases describe --database="(default)" >/dev/null 2>&1 || \
  gcloud firestore databases create --location="$REGION"
if ! gcloud firestore indexes composite list --format=json | grep -q '"vectorConfig"'; then
  gcloud firestore indexes composite create --collection-group=regulations \
    --query-scope=collection \
    --field-config='field-path=embedding,vector-config={"dimension":"768","flat":"{}"}'
fi

echo "== 4. Place to keep Docker images"
gcloud artifacts repositories describe "$REPO" --location="$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "$REPO" --location="$REGION" --repository-format=docker

echo "== 5. Four service accounts, one for each job"
for name in hearing-worker hearing-api hearing-trigger hearing-build; do
  email="$name@$PROJECT_ID.iam.gserviceaccount.com"
  gcloud iam service-accounts describe "$email" >/dev/null 2>&1 || \
    gcloud iam service-accounts create "$name"
done
sleep 15   # new accounts need a moment before they can get permissions

grant() { # grant ACCOUNT ROLE, on the project
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" \
    --role="$2" --condition=None --quiet >/dev/null
  echo "   $1 -> $2"
}
grant_bucket() { # grant_bucket BUCKET ACCOUNT ROLE, on one bucket only
  gcloud storage buckets add-iam-policy-binding "gs://$1" --member="serviceAccount:$2" \
    --role="$3" >/dev/null
  echo "   $2 -> $3 (only gs://$1)"
}
grant "$WORKER_SA" roles/datastore.user
grant "$WORKER_SA" roles/aiplatform.user
grant_bucket "$BUCKET" "$WORKER_SA" roles/storage.objectViewer
grant "$API_SA" roles/datastore.user
grant_bucket "$BUCKET" "$API_SA" roles/storage.objectCreator
grant "$TRIGGER_SA" roles/eventarc.eventReceiver
grant "$BUILD_SA" roles/run.developer
grant "$BUILD_SA" roles/artifactregistry.writer
grant "$BUILD_SA" roles/logging.logWriter
grant_bucket "$BUILD_BUCKET" "$BUILD_SA" roles/storage.objectViewer
for sa in "$WORKER_SA" "$API_SA"; do   # the build may deploy services that run as these two
  gcloud iam service-accounts add-iam-policy-binding "$sa" \
    --member="serviceAccount:$BUILD_SA" --role=roles/iam.serviceAccountUser >/dev/null
done

echo "== 6. Let Cloud Storage send events"
grant "$(gcloud storage service-agent --project="$PROJECT_ID")" roles/pubsub.publisher
echo "Setup finished."
