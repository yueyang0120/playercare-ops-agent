variable "project_id" {
  description = "GCP Project ID hosting the PlayerCare Ops Agent."
  type        = string
}

variable "region" {
  description = "Primary GCP region for Cloud Run, Artifact Registry, and Vertex AI."
  type        = string
  default     = "us-west1"
}

variable "container_image" {
  description = "Full Artifact Registry image URI for the Cloud Run service."
  type        = string
}

variable "invoker_member" {
  description = "Explicit IAM principal allowed to invoke Cloud Run (e.g. serviceAccount:gateway@project.iam.gserviceaccount.com). Public access is forbidden."
  type        = string
  default     = ""

  validation {
    condition     = !contains(["allUsers", "allAuthenticatedUsers"], var.invoker_member)
    error_message = "Public unauthenticated invokers (allUsers / allAuthenticatedUsers) are forbidden for PlayerCare refund endpoints."
  }
}
