terraform {
  required_version = ">= 1.6.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_project_service" "required_apis" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "run.googleapis.com",
    "cloudtrace.googleapis.com",
    "logging.googleapis.com",
    "dlp.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "agent_sa" {
  account_id   = "playercare-ops-sa"
  display_name = "PlayerCare Ops Agent Runtime Service Account"
}

# Least-privilege project-level IAM bindings (never basic roles like roles/editor)
resource "google_project_iam_member" "agent_runtime_roles" {
  for_each = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/logging.logWriter",
    "roles/dlp.user",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.agent_sa.email}"
}

resource "google_artifact_registry_repository" "agent_repo" {
  location      = var.region
  repository_id = "playercare-agent"
  format        = "DOCKER"
  depends_on    = [google_project_service.required_apis]
}

resource "google_storage_bucket" "eval_artifacts" {
  name                        = "${var.project_id}-playercare-eval-artifacts"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
}

resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = "playercare-gemini-api-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.required_apis]
}

# Resource-scoped Secret Manager permission: only this single secret, not the whole project
resource "google_secret_manager_secret_iam_member" "gemini_api_key_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.gemini_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent_sa.email}"
}

resource "google_cloud_run_v2_service" "playercare_service" {
  name     = "playercare-ops-agent"
  location = var.region
  # Restrict ingress to internal VPC + Load Balancer (ALB + Cloud Armor / IAP)
  ingress = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"

  template {
    service_account = google_service_account.agent_sa.email

    scaling {
      min_instance_count = 1
      max_instance_count = 10
    }

    containers {
      image = var.container_image

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "ENABLE_CLOUD_TRACE"
        value = "true"
      }
      env {
        name  = "ENABLE_CLOUD_DLP"
        value = "true"
      }
      # Mount secret dynamically from Secret Manager (never plaintext var/env or tfstate)
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.gemini_api_key.secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.required_apis,
    google_secret_manager_secret_iam_member.gemini_api_key_accessor,
  ]
}

# Explicit authorized caller only (e.g. API Gateway / BFF SA); allUsers is forbidden
resource "google_cloud_run_v2_service_iam_member" "authorized_invoker" {
  count    = var.invoker_member != "" ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.playercare_service.name
  role     = "roles/run.invoker"
  member   = var.invoker_member
}
