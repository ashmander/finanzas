# ~150 MB per compressed image: keeping 3 stays inside the 0.5 GB free tier (research R18).
resource "google_artifact_registry_repository" "app" {
  location      = var.region
  repository_id = "finanzas"
  format        = "DOCKER"

  cleanup_policy_dry_run = false

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 3
    }
  }

  cleanup_policies {
    id     = "delete-older"
    action = "DELETE"
    condition {
      tag_state  = "ANY"
      older_than = "604800s" # 7 days; the 3 most recent are kept regardless
    }
  }

  depends_on = [google_project_service.this]
}
