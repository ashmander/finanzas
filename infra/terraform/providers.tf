provider "google" {
  project = var.project_id
  region  = var.region
  # Budgets and some APIs bill against the project that calls them.
  user_project_override = true
  billing_project       = var.project_id
}
