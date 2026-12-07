# One Cloud Run service serves API + SPA (research R3); jobs reuse the same image and the
# same configuration, because migrations/env.py builds Settings() and production validates
# everything (research R6 › Configuración de los jobs).
locals {
  plain_env = merge(
    {
      FINANZAS_ENV                     = "production"
      FINANZAS_COOKIE_SECURE           = "true"
      FINANZAS_CORS_ORIGINS            = jsonencode([var.public_origin])
      FINANZAS_TRUSTED_PROXY_HOPS      = "1"
      FINANZAS_DATA_CONTROLLER_NAME    = var.data_controller_name
      FINANZAS_DATA_CONTROLLER_CONTACT = var.data_controller_contact
      FINANZAS_STT_PROVIDER            = "openai"
      FINANZAS_LLM_PROVIDER            = "openai"
      FINANZAS_LOG_LEVEL               = "INFO"
    },
    var.otel_endpoint == null ? {} : { FINANZAS_OTEL_ENDPOINT = var.otel_endpoint },
  )

  # Env var name → secret id. Resolved when each instance or execution starts ("latest").
  secret_env = { for name, secret in google_secret_manager_secret.this : name => secret.secret_id }
}

resource "google_cloud_run_v2_service" "app" {
  name                = "finanzas"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = true

  template {
    service_account = google_service_account.app.email
    # Login and voice limits live in memory: exactly one instance (FR-004).
    max_instance_request_concurrency = 40

    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image = var.image

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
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

      startup_probe {
        http_get {
          path = "/api/v1/health"
        }
        initial_delay_seconds = 0
        period_seconds        = 2
        timeout_seconds       = 2
        failure_threshold     = 15
      }
    }
  }

  lifecycle {
    # infra/deploy.sh changes the image; Terraform must not roll it back (research R2).
    ignore_changes = [
      template[0].containers[0].image,
      client,
      client_version,
    ]
  }

  depends_on = [google_secret_manager_secret_iam_member.app_secret_accessor]
}

# Public app: anyone may reach it; the API itself requires a session (ADR 0003).
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.app.name
  location = google_cloud_run_v2_service.app.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_job" "migrate" {
  name                = "finanzas-migrate"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = google_service_account.app.email
      max_retries     = 0
      timeout         = "300s"

      containers {
        image   = var.image
        command = ["alembic"]
        args    = ["upgrade", "head"]

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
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

  depends_on = [google_secret_manager_secret_iam_member.app_secret_accessor]
}

# Operator commands (python -m finanzas.ops.users ...), run with
# `gcloud run jobs execute finanzas-ops --args=...` (research R13).
resource "google_cloud_run_v2_job" "ops" {
  name                = "finanzas-ops"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = google_service_account.app.email
      max_retries     = 0
      timeout         = "300s"

      containers {
        image   = var.image
        command = ["python", "-m"]

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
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

  depends_on = [google_secret_manager_secret_iam_member.app_secret_accessor]
}
