# Runtime identity of the service and every job (research R8).
resource "google_service_account" "app" {
  account_id   = "finanzas-app"
  display_name = "Finanzas: servicio y jobs de Cloud Run"
}

resource "google_project_iam_member" "app_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.app.member
}

resource "google_secret_manager_secret_iam_member" "app_secret_accessor" {
  for_each = google_secret_manager_secret.this

  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.app.member
}

# Cloud Scheduler runs the backup job with this identity (research R15); its run.invoker
# binding on that job is in backups.tf.
resource "google_service_account" "scheduler" {
  account_id   = "finanzas-scheduler"
  display_name = "Finanzas: Cloud Scheduler (copias)"
}

# Cloud Build builds and pushes the image (infra/deploy.sh, research R7).
resource "google_service_account" "build" {
  account_id   = "finanzas-build"
  display_name = "Finanzas: Cloud Build"
}

resource "google_project_iam_member" "build_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.build.member
}

# Reads the uploaded source from the <project>_cloudbuild bucket.
resource "google_project_iam_member" "build_source_reader" {
  project = var.project_id
  role    = "roles/storage.objectViewer"
  member  = google_service_account.build.member
}

resource "google_artifact_registry_repository_iam_member" "build_writer" {
  location   = google_artifact_registry_repository.app.location
  repository = google_artifact_registry_repository.app.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.build.member
}
