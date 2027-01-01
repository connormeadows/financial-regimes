locals {
  region = "us-central1"
}

provider "google" {
  project = var.project_id
  region  = local.region
}

resource "google_project_service" "api" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
    "sqladmin.googleapis.com",
    "storage.googleapis.com",
    "storagetransfer.googleapis.com",
    "sts.googleapis.com",
    "iamcredentials.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

resource "google_compute_network" "production" {
  name                    = "regimes-production"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.api]
}

resource "google_compute_subnetwork" "run" {
  name                     = "regimes-run"
  network                  = google_compute_network.production.id
  ip_cidr_range            = "10.80.0.0/24"
  private_ip_google_access = true
}

resource "google_compute_global_address" "sql" {
  name          = "regimes-sql-private-services"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 24
  network       = google_compute_network.production.id
}

resource "google_service_networking_connection" "sql" {
  network                 = google_compute_network.production.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.sql.name]
}

resource "google_sql_database_instance" "production" {
  name                = "regimes-postgres"
  region              = local.region
  database_version    = "POSTGRES_17"
  deletion_protection = true

  settings {
    tier                        = var.sql_tier
    edition                     = "ENTERPRISE"
    availability_type           = "ZONAL"
    disk_autoresize             = true
    deletion_protection_enabled = true

    ip_configuration {
      ipv4_enabled    = false
      private_network = google_compute_network.production.id
      ssl_mode        = "ENCRYPTED_ONLY"
    }

    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
    }

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      location                       = var.backup_region
      transaction_log_retention_days = 7

      backup_retention_settings {
        retained_backups = 14
        retention_unit   = "COUNT"
      }
    }
  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [google_service_networking_connection.sql]
}

resource "google_sql_database" "regimes" {
  name     = "regimes"
  instance = google_sql_database_instance.production.name
}

resource "google_service_account" "runtime" {
  for_each     = toset(["api", "worker"])
  account_id   = "regimes-${each.key}"
  display_name = "Regimes ${each.key}"
  depends_on   = [google_project_service.api]
}

locals {
  sql_runtime_roles = {
    for pair in setproduct(keys(google_service_account.runtime), ["roles/cloudsql.client", "roles/cloudsql.instanceUser"]) :
    "${pair[0]}:${pair[1]}" => { identity = pair[0], role = pair[1] }
  }
}

resource "google_project_iam_member" "runtime_sql" {
  for_each = local.sql_runtime_roles
  project  = var.project_id
  role     = each.value.role
  member   = google_service_account.runtime[each.value.identity].member
}

resource "google_sql_user" "runtime" {
  for_each = google_service_account.runtime
  name     = trimsuffix(each.value.email, ".gserviceaccount.com")
  instance = google_sql_database_instance.production.name
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}

resource "google_artifact_registry_repository" "runtime" {
  location      = local.region
  repository_id = "regimes"
  format        = "DOCKER"
  depends_on    = [google_project_service.api]
}

resource "google_artifact_registry_repository_iam_member" "publisher" {
  for_each   = var.publisher_members
  location   = google_artifact_registry_repository.runtime.location
  repository = google_artifact_registry_repository.runtime.name
  role       = "roles/artifactregistry.writer"
  member     = each.value
}

resource "google_secret_manager_secret" "runtime" {
  for_each  = var.secret_ids
  secret_id = each.value

  replication {
    auto {}
  }

  depends_on = [google_project_service.api]
}

resource "google_storage_bucket" "artifacts" {
  name                        = "${var.project_id}-regimes-artifacts"
  location                    = upper(local.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_storage_bucket" "backups" {
  name                        = "${var.project_id}-regimes-backups"
  location                    = upper(var.backup_region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  artifact_runtime_roles = {
    for pair in setproduct(keys(google_service_account.runtime), ["roles/storage.objectCreator", "roles/storage.objectViewer"]) :
    "${pair[0]}:${pair[1]}" => { identity = pair[0], role = pair[1] }
  }
}

resource "google_storage_bucket_iam_member" "artifacts" {
  for_each = local.artifact_runtime_roles
  bucket   = google_storage_bucket.artifacts.name
  role     = each.value.role
  member   = google_service_account.runtime[each.value.identity].member
}

data "google_storage_transfer_project_service_account" "backup" {
  project    = var.project_id
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "backup_read" {
  for_each = toset(["roles/storage.legacyBucketReader", "roles/storage.objectViewer"])
  bucket   = google_storage_bucket.artifacts.name
  role     = each.value
  member   = "serviceAccount:${data.google_storage_transfer_project_service_account.backup.email}"
}

resource "google_storage_bucket_iam_member" "backup_write" {
  for_each = toset(["roles/storage.legacyBucketReader", "roles/storage.objectCreator", "roles/storage.objectViewer"])
  bucket   = google_storage_bucket.backups.name
  role     = each.value
  member   = "serviceAccount:${data.google_storage_transfer_project_service_account.backup.email}"
}

resource "google_storage_transfer_job" "daily_artifacts" {
  description = "Daily off-site copy of immutable Regimes artifacts"
  project     = var.project_id

  transfer_spec {
    gcs_data_source {
      bucket_name = google_storage_bucket.artifacts.name
    }

    gcs_data_sink {
      bucket_name = google_storage_bucket.backups.name
    }

    transfer_options {
      overwrite_when                            = "NEVER"
      delete_objects_unique_in_sink             = false
      delete_objects_from_source_after_transfer = false
    }
  }

  schedule {
    schedule_start_date {
      year  = 2020
      month = 1
      day   = 1
    }

    start_time_of_day {
      hours   = 2
      minutes = 0
      seconds = 0
      nanos   = 0
    }

    repeat_interval = "86400s"
  }

  depends_on = [
    google_storage_bucket_iam_member.backup_read,
    google_storage_bucket_iam_member.backup_write,
  ]
}

output "runtime" {
  description = "Non-secret foundation inputs consumed by the runtime root."
  value = {
    project_id        = var.project_id
    network           = google_compute_network.production.id
    subnetwork        = google_compute_subnetwork.run.id
    database_name     = google_sql_database.regimes.name
    database_instance = google_sql_database_instance.production.connection_name
    artifact_bucket   = google_storage_bucket.artifacts.name
    repository_url    = "${local.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.runtime.repository_id}"
    service_accounts  = { for name, sa in google_service_account.runtime : name => sa.email }
    database_users    = { for name, user in google_sql_user.runtime : name => user.name }
  }
}

output "backup_bucket" {
  value = google_storage_bucket.backups.name
}
