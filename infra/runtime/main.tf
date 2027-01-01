locals {
  region  = "us-central1"
  service = "regimes-mcp"
  job     = "regimes-research"
  shared_env = {
    REGIMES_DATABASE_NAME     = var.foundation.database_name
    REGIMES_DATABASE_INSTANCE = var.foundation.database_instance
    REGIMES_ARTIFACT_BUCKET   = var.foundation.artifact_bucket
  }
  api_env = merge(local.shared_env, {
    REGIMES_DATABASE_USER  = var.foundation.database_users.api
    REGIMES_OAUTH_ISSUER   = var.oauth.issuer
    REGIMES_OAUTH_AUDIENCE = var.oauth.audience
    REGIMES_OWNER_SUBJECT  = var.oauth.owner
    REGIMES_JOB_NAME       = "projects/${var.foundation.project_id}/locations/${local.region}/jobs/${local.job}"
  })
  worker_env = merge(local.shared_env, {
    REGIMES_DATABASE_USER = var.foundation.database_users.worker
  })
  secret_access = merge([
    for role, environment in var.secret_env : {
      for id in toset([for secret in values(environment) : secret.id]) :
      "${role}:${id}" => { role = role, id = id }
    }
  ]...)
}

provider "google" {
  project = var.foundation.project_id
  region  = local.region
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each  = local.secret_access
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${var.foundation.service_accounts[each.value.role]}"
}

resource "google_cloud_run_v2_service" "mcp" {
  name                 = local.service
  location             = local.region
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = var.public_endpoint
  deletion_protection  = true

  template {
    service_account = var.foundation.service_accounts.api
    timeout         = "120s"

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"

      network_interfaces {
        network    = var.foundation.network
        subnetwork = var.foundation.subnetwork
      }
    }

    containers {
      image = var.image
      args  = ["serve-http"]

      ports {
        container_port = 8080
      }

      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }

      dynamic "env" {
        for_each = local.api_env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = var.secret_env.api
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value.id
              version = env.value.version
            }
          }
        }
      }
    }
  }

  lifecycle {
    precondition {
      condition     = startswith(var.image, "${var.foundation.repository_url}/")
      error_message = "The image must be published to the Regimes Artifact Registry repository."
    }
    precondition {
      condition     = length(setintersection(toset(keys(local.api_env)), toset(keys(var.secret_env.api)))) == 0
      error_message = "Secret variables cannot override standard API configuration."
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime]
}

resource "google_cloud_run_v2_job" "research" {
  name                = local.job
  location            = local.region
  deletion_protection = true

  template {
    task_count  = 1
    parallelism = 1

    template {
      service_account = var.foundation.service_accounts.worker
      timeout         = "3600s"
      max_retries     = 1

      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"

        network_interfaces {
          network    = var.foundation.network
          subnetwork = var.foundation.subnetwork
        }
      }

      containers {
        image = var.image
        args  = ["work"]

        resources {
          limits = { cpu = "2", memory = "2Gi" }
        }

        dynamic "env" {
          for_each = local.worker_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = var.secret_env.worker
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value.id
                version = env.value.version
              }
            }
          }
        }
      }
    }
  }

  lifecycle {
    precondition {
      condition     = startswith(var.image, "${var.foundation.repository_url}/")
      error_message = "The image must be published to the Regimes Artifact Registry repository."
    }
    precondition {
      condition     = length(setintersection(toset(keys(local.worker_env)), toset(keys(var.secret_env.worker)))) == 0
      error_message = "Secret variables cannot override standard worker configuration."
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime]
}

resource "google_cloud_run_v2_job_iam_member" "launch" {
  project  = var.foundation.project_id
  location = google_cloud_run_v2_job.research.location
  name     = google_cloud_run_v2_job.research.name
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${var.foundation.service_accounts.api}"
}

resource "google_logging_metric" "runtime_errors" {
  name   = "regimes_runtime_errors"
  filter = <<-FILTER
    severity >= ERROR AND (
      (resource.type = "cloud_run_revision" AND resource.labels.service_name = "${local.service}") OR
      (resource.type = "cloud_run_job" AND resource.labels.job_name = "${local.job}")
    )
  FILTER

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

resource "google_monitoring_alert_policy" "runtime_errors" {
  count                 = length(var.notification_channels) == 0 ? 0 : 1
  display_name          = "Regimes runtime errors"
  combiner              = "OR"
  notification_channels = var.notification_channels

  dynamic "conditions" {
    for_each = toset(["cloud_run_revision", "cloud_run_job"])
    content {
      display_name = "Regimes errors in ${conditions.value}"

      condition_threshold {
        filter          = "metric.type = \"logging.googleapis.com/user/${google_logging_metric.runtime_errors.name}\" AND resource.type = \"${conditions.value}\""
        comparison      = "COMPARISON_GT"
        duration        = "0s"
        threshold_value = 0

        aggregations {
          alignment_period   = "300s"
          per_series_aligner = "ALIGN_SUM"
        }
      }
    }
  }
}

output "service_url" {
  value = google_cloud_run_v2_service.mcp.uri
}

output "job_name" {
  value = google_cloud_run_v2_job.research.name
}
