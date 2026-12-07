# Remote state in a versioned GCS bucket created once by hand (infra/README.md › Bootstrap):
#   terraform init -backend-config="bucket=<state-bucket>" -backend-config="prefix=finanzas/prod"
terraform {
  backend "gcs" {}
}
