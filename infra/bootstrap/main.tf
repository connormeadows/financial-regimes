provider "google" {
  region = "us-central1"
}

variable "project_id" {
  type = string
}

variable "billing_account" {
  type = string
}

variable "folder_id" {
  type    = string
  default = null
}

variable "organization_id" {
  type    = string
  default = null
}

variable "state_bucket" {
  type = string
}

variable "state_operators" {
  description = "IAM member strings for principals that need read/write state access."
  type        = set(string)
  default     = []
}

resource "google_project" "regimes" {
  project_id      = var.project_id
  name            = "Regimes"
  billing_account = var.billing_account
  folder_id       = var.folder_id
  org_id          = var.organization_id
  deletion_policy = "PREVENT"
}

resource "google_project_service" "storage" {
  project            = google_project.regimes.project_id
  service            = "storage.googleapis.com"
  disable_on_destroy = false
}

resource "google_storage_bucket" "state" {
  project                     = google_project.regimes.project_id
  name                        = var.state_bucket
  location                    = "US-CENTRAL1"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [google_project_service.storage]
}

resource "google_storage_bucket_iam_member" "state_operator" {
  for_each = var.state_operators
  bucket   = google_storage_bucket.state.name
  role     = "roles/storage.objectAdmin"
  member   = each.value
}

output "project_id" {
  value = google_project.regimes.project_id
}

output "state_bucket" {
  value = google_storage_bucket.state.name
}
