mock_provider "google" {
  mock_resource "google_compute_network" {
    defaults = {
      id = "projects/regimes-test-project/global/networks/regimes-production"
    }
  }

  mock_resource "google_service_account" {
    defaults = {
      email  = "fake-runtime@regimes-test-project.iam.gserviceaccount.com"
      member = "serviceAccount:fake-runtime@regimes-test-project.iam.gserviceaccount.com"
    }
  }

  mock_data "google_storage_transfer_project_service_account" {
    defaults = {
      email = "fake-transfer@regimes-test-project.iam.gserviceaccount.com"
    }
  }
}

variables {
  project_id    = "regimes-test-project"
  backup_region = "us-east1"
}

run "private_zonal_database_with_off_site_backup" {
  command = plan

  assert {
    condition = (
      google_sql_database_instance.production.region == "us-central1" &&
      google_sql_database_instance.production.settings[0].availability_type == "ZONAL" &&
      !google_sql_database_instance.production.settings[0].ip_configuration[0].ipv4_enabled &&
      google_sql_database_instance.production.settings[0].backup_configuration[0].point_in_time_recovery_enabled &&
      google_sql_database_instance.production.settings[0].backup_configuration[0].location == "us-east1"
    )
    error_message = "Production requires private zonal Cloud SQL and off-site point-in-time backups."
  }

  assert {
    condition = (
      google_storage_bucket.backups.location == "US-EAST1" &&
      google_storage_transfer_job.daily_artifacts.transfer_spec[0].transfer_options[0].overwrite_when == "NEVER" &&
      !google_storage_transfer_job.daily_artifacts.transfer_spec[0].transfer_options[0].delete_objects_unique_in_sink
    )
    error_message = "Daily copies must persist in the backup region without overwrites or mirrored deletions."
  }
}

run "reject_primary_region_for_backups" {
  command = plan

  variables {
    backup_region = "us-central1"
  }

  expect_failures = [var.backup_region]
}
