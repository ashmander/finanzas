output "service_url" {
  description = "Public URL of the app (use it as public_origin if there is no custom domain)."
  value       = google_cloud_run_v2_service.app.uri
}

output "image_repository" {
  description = "Artifact Registry path for infra/deploy.sh."
  value       = "${google_artifact_registry_repository.app.location}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.app.repository_id}/app"
}

output "build_service_account" {
  value = google_service_account.build.id
}

output "backups_bucket" {
  value = google_storage_bucket.backups.name
}
