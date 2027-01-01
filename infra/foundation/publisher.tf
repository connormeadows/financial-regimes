resource "google_iam_workload_identity_pool" "github" {
  count                     = var.github_publisher == null ? 0 : 1
  workload_identity_pool_id = "regimes-github"
  display_name              = "Regimes GitHub Actions"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  count                              = var.github_publisher == null ? 0 : 1
  workload_identity_pool_id          = google_iam_workload_identity_pool.github[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub Actions"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
  }

  attribute_condition = join(" && ", [
    "assertion.repository_owner_id == ${jsonencode(var.github_publisher.owner_id)}",
    "assertion.repository_id == ${jsonencode(var.github_publisher.repository_id)}",
    "assertion.ref == ${jsonencode(var.github_publisher.ref)}",
  ])
}

resource "google_service_account" "publisher" {
  count        = var.github_publisher == null ? 0 : 1
  account_id   = "regimes-publisher"
  display_name = "Regimes image publisher"
  depends_on   = [google_project_service.api]
}

resource "google_service_account_iam_member" "publisher_federation" {
  count              = var.github_publisher == null ? 0 : 1
  service_account_id = google_service_account.publisher[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github[0].name}/attribute.repository_id/${var.github_publisher.repository_id}"
}

resource "google_artifact_registry_repository_iam_member" "federated_publisher" {
  count      = var.github_publisher == null ? 0 : 1
  location   = google_artifact_registry_repository.runtime.location
  repository = google_artifact_registry_repository.runtime.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.publisher[0].member
}

output "github_publisher" {
  value = var.github_publisher == null ? null : {
    provider        = google_iam_workload_identity_pool_provider.github[0].name
    service_account = google_service_account.publisher[0].email
  }
}
