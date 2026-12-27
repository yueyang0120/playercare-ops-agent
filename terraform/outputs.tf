output "service_url" {
  description = "Cloud Run service endpoint URL."
  value       = google_cloud_run_v2_service.playercare_service.uri
}

output "service_account_email" {
  description = "Dedicated runtime service account email."
  value       = google_service_account.agent_sa.email
}

output "eval_bucket_name" {
  description = "GCS bucket for ADK evaluation results."
  value       = google_storage_bucket.eval_artifacts.name
}
