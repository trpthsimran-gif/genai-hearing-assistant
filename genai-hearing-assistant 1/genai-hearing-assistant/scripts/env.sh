# Shared names. Every other script reads this file first.
export PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
if [ -z "$PROJECT_ID" ]; then echo "Run first: gcloud config set project YOUR_PROJECT_ID"; exit 1; fi
export REGION="us-central1"
export BUCKET="${PROJECT_ID}-hearings"
export BUILD_BUCKET="${PROJECT_ID}-build-source"
export REPO="hearing-assistant"
export WORKER_SA="hearing-worker@${PROJECT_ID}.iam.gserviceaccount.com"
export API_SA="hearing-api@${PROJECT_ID}.iam.gserviceaccount.com"
export TRIGGER_SA="hearing-trigger@${PROJECT_ID}.iam.gserviceaccount.com"
export BUILD_SA="hearing-build@${PROJECT_ID}.iam.gserviceaccount.com"
