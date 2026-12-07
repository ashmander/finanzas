variable "project_id" {
  description = "GCP project id."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Artifact Registry and the backups bucket (research R3)."
  type        = string
  default     = "us-east1"
}

variable "billing_account" {
  description = "Billing account id (XXXXXX-XXXXXX-XXXXXX) for the monthly budget."
  type        = string
}

variable "owner_email" {
  description = "Email that receives budget and backup alerts."
  type        = string
}

variable "public_origin" {
  description = "Public HTTPS origin of the app, e.g. https://finanzas-xxxx.a.run.app (FINANZAS_CORS_ORIGINS)."
  type        = string

  validation {
    condition     = startswith(var.public_origin, "https://")
    error_message = "public_origin must start with https://."
  }
}

variable "data_controller_name" {
  description = "Data controller shown in the data policy (Ley 1581)."
  type        = string
}

variable "data_controller_contact" {
  description = "Contact channel of the data controller (email)."
  type        = string
}

variable "image" {
  description = "Initial image; later deploys change it with infra/deploy.sh (Terraform ignores it)."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "budget_amount_usd" {
  description = "Monthly budget alert threshold in USD (spec SC-008)."
  type        = number
  default     = 5
}

variable "otel_endpoint" {
  description = "OTLP/HTTP traces endpoint (Arize AX: https://otlp.arize.com/v1/traces). Null = tracing off. Space ID and API key go in the FINANZAS_OTEL_HEADERS secret."
  type        = string
  default     = null
}

variable "budget_currency" {
  description = "Must match the billing account currency (budgets fail otherwise)."
  type        = string
  default     = "USD"
}
