# Logs kept 90 days (FR-024, research R16); traces are kept 15 days by the trace provider.
resource "google_logging_project_bucket_config" "default" {
  project        = var.project_id
  location       = "global"
  bucket_id      = "_Default"
  retention_days = 90
}
