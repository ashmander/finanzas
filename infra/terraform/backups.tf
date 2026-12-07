# Daily logical backup of the database outside it (FR-021, research R15).
resource "google_storage_bucket" "backups" {
  name                        = "finanzas-backups-${var.project_id}"
  location                    = upper(var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  lifecycle_rule {
    condition {
      age = 35
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.this]
}

resource "google_storage_bucket_iam_member" "app_backups_writer" {
  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.app.member
}

resource "google_cloud_run_v2_job" "backup" {
  name                = "finanzas-backup"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = google_service_account.app.email
      max_retries     = 1
      timeout         = "900s"

      volumes {
        name = "backups"
        gcs {
          bucket    = google_storage_bucket.backups.name
          read_only = false
        }
      }

      containers {
        image   = var.image
        command = ["sh", "-c"]
        args    = ["exec python -m finanzas.ops.backup backup \"/backups/finanzas-$(date -u +%Y-%m-%dT%H%M%SZ).dump\""]

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
        }

        volume_mounts {
          name       = "backups"
          mount_path = "/backups"
        }

        dynamic "env" {
          for_each = local.plain_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = local.secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].template[0].containers[0].image, client, client_version]
  }

  depends_on = [
    google_secret_manager_secret_iam_member.app_secret_accessor,
    google_storage_bucket_iam_member.app_backups_writer,
  ]
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_backup" {
  name     = google_cloud_run_v2_job.backup.name
  location = google_cloud_run_v2_job.backup.location
  role     = "roles/run.invoker"
  member   = google_service_account.scheduler.member
}

resource "google_cloud_scheduler_job" "backup" {
  name      = "finanzas-backup-daily"
  region    = var.region
  schedule  = "0 3 * * *"
  time_zone = "America/Bogota"

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.backup.name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_backup]
}
