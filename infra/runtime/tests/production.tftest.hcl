mock_provider "google" {}

variables {
  foundation = {
    project_id        = "regimes-test-project"
    network           = "projects/regimes-test-project/global/networks/regimes-production"
    subnetwork        = "projects/regimes-test-project/regions/us-central1/subnetworks/regimes-run"
    database_name     = "regimes"
    database_instance = "regimes-test-project:us-central1:regimes-postgres"
    artifact_bucket   = "regimes-test-project-regimes-artifacts"
    repository_url    = "us-central1-docker.pkg.dev/regimes-test-project/regimes"
    service_accounts = {
      api    = "regimes-api@regimes-test-project.iam.gserviceaccount.com"
      worker = "regimes-worker@regimes-test-project.iam.gserviceaccount.com"
    }
    database_users = {
      api    = "regimes-api@regimes-test-project.iam"
      worker = "regimes-worker@regimes-test-project.iam"
    }
  }
  image = "us-central1-docker.pkg.dev/regimes-test-project/regimes/app@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  oauth = {
    issuer   = "https://issuer.example"
    audience = "https://mcp.example"
    owner    = "test-owner"
  }
}

run "private_service_and_shared_release_digest" {
  command = plan

  assert {
    condition = (
      !google_cloud_run_v2_service.mcp.invoker_iam_disabled &&
      google_cloud_run_v2_service.mcp.template[0].containers[0].image == var.image &&
      google_cloud_run_v2_job.research.template[0].template[0].containers[0].image == var.image
    )
    error_message = "Runtime must default to authenticated ingress and share the approved image digest."
  }
}

run "reject_mutable_image_tag" {
  command = plan

  variables {
    image = "us-central1-docker.pkg.dev/regimes-test-project/regimes/app:latest"
  }

  expect_failures = [var.image]
}
