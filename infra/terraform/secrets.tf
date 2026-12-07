# Only the containers: values are added by hand with `gcloud secrets versions add` so they
# never reach the Terraform state (research R2, infra/README.md › Secretos).
locals {
  secret_names = toset([
    "FINANZAS_DATABASE_URL",
    "FINANZAS_OPENAI_API_KEY",
    "FINANZAS_VOICE_NOTE_SECRET",
    "FINANZAS_INVITED_EMAILS",
    "FINANZAS_OTEL_HEADERS",
  ])
}

resource "google_secret_manager_secret" "this" {
  for_each = local.secret_names

  secret_id = lower(replace(each.value, "_", "-"))

  replication {
    auto {}
  }

  depends_on = [google_project_service.this]
}
