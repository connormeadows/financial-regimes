variable "foundation" {
  description = "The foundation root's runtime output."
  type = object({
    project_id        = string
    network           = string
    subnetwork        = string
    database_name     = string
    database_instance = string
    artifact_bucket   = string
    repository_url    = string
    service_accounts  = object({ api = string, worker = string })
    database_users    = object({ api = string, worker = string })
  })
}

variable "image" {
  description = "Artifact Registry image pinned by SHA-256 digest."
  type        = string

  validation {
    condition     = can(regex("@sha256:[a-f0-9]{64}$", var.image))
    error_message = "Specify an image pinned to an immutable SHA-256 digest."
  }
}

variable "oauth" {
  type = object({
    issuer   = string
    audience = string
    owner    = string
  })

  validation {
    condition     = startswith(var.oauth.issuer, "https://") && trimspace(var.oauth.audience) != "" && trimspace(var.oauth.owner) != ""
    error_message = "Provide an HTTPS issuer, a nonempty audience, and the authorized owner subject."
  }
}

variable "public_endpoint" {
  description = "Disable Cloud Run invoker IAM once the deployed image has verified application-layer OAuth."
  type        = bool
  default     = false
}

variable "secret_env" {
  description = "Environment variable names mapped to Secret Manager IDs and explicit versions, per execution mode."
  type = object({
    api    = optional(map(object({ id = string, version = string })), {})
    worker = optional(map(object({ id = string, version = string })), {})
  })
  default = {}
}

variable "notification_channels" {
  description = "Existing Cloud Monitoring notification channel resource names for runtime error alerts."
  type        = set(string)
  default     = []
}
