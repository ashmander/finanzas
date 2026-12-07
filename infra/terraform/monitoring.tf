resource "google_monitoring_notification_channel" "owner_email" {
  display_name = "Dueño (email)"
  type         = "email"
  labels = {
    email_address = var.owner_email
  }

  depends_on = [google_project_service.this]
}

# A failed backup must not go unnoticed (FR-021, research R15).
resource "google_monitoring_alert_policy" "backup_failed" {
  display_name = "Copia de la base fallida"
  combiner     = "OR"

  conditions {
    display_name = "finanzas-backup terminó con error"
    condition_threshold {
      filter          = "resource.type = \"cloud_run_job\" AND resource.labels.job_name = \"${google_cloud_run_v2_job.backup.name}\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"

      aggregations {
        alignment_period   = "300s"
        per_series_aligner = "ALIGN_DELTA"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.owner_email.id]

  documentation {
    content   = "La copia diaria de la base falló. Ver infra/README.md › Copias y restauración."
    mime_type = "text/markdown"
  }
}
