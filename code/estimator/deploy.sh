#!/bin/bash
# Build the Set B images with Cloud Build as the study's runner account, then deploy and run the jobs. Usage: bash deploy.sh build|tok|render
set -e
P=${GCP_PROJECT:?set GCP_PROJECT}; R=${REGION:-us-central1}
SA=${RUN_SA:?set RUN_SA to the service account email}
IMG=$R-docker.pkg.dev/$P/cloud-run-source-deploy
B="--service-account projects/$P/serviceAccounts/$SA --gcs-source-staging-dir gs://$P-crawl/build/src --gcs-log-dir gs://$P-crawl/build/logs --region $R --quiet"
case "$1" in
build)
  gcloud builds submit tokenize --tag $IMG/est-tokenize:v1 $B
  gcloud builds submit render --tag $IMG/est-crawl:v1 $B ;;
keys)
  gcloud builds submit keys --tag $IMG/est-keys:v1 $B
  gcloud run jobs deploy est-keys --image $IMG/est-keys:v1 --region $R --tasks 50 --parallelism 50 \
    --max-retries 2 --task-timeout 3600 --cpu 2 --memory 4Gi --service-account $SA --set-env-vars GCP_PROJECT=$P --quiet
  gcloud run jobs execute est-keys --region $R --wait ;;
tok)
  gcloud run jobs deploy est-tokenize --image $IMG/est-tokenize:v1 --region $R --tasks 100 --parallelism 50 \
    --max-retries 2 --task-timeout 3600 --cpu 2 --memory 4Gi --service-account $SA \
    --set-env-vars GCP_PROJECT=$P,SRC=$P.est.setb,OUTP=est/setb_tok,BUCKET=$P-crawl --quiet
  gcloud run jobs execute est-tokenize --region $R --async ;;
tok_a)
  gcloud run jobs execute est-tokenize --region $R --async --update-env-vars SRC=$P.est.seta_bodies,OUTP=est/seta_tok ;;
render)
  gcloud run jobs deploy est-crawl --image $IMG/est-crawl:v1 --region $R --tasks 100 --parallelism 50 \
    --max-retries 1 --task-timeout 10800 --cpu 2 --memory 4Gi --service-account $SA \
    --set-env-vars GCP_PROJECT=$P,SAMPLE=$P.est.render_sample,RUN_ID=est1,VANTAGE=us-central1,NO_SHOT=1,BUCKET=$P-crawl --quiet
  gcloud run jobs execute est-crawl --region $R --async ;;
esac
