variable "project_id" {
  type = string
}

variable "backup_region" {
  type = string

  validation {
    condition     = can(regex("^[a-z]+(-[a-z]+)+[0-9]+$", var.backup_region)) && var.backup_region != "us-central1"
    error_message = "Choose a Google Cloud region other than us-central1."
  }
}

variable "sql_tier" {
  type    = string
  default = "db-custom-1-3840"
}

variable "secret_ids" {
  description = "Secret containers to provision. Populate versions outside OpenTofu."
  type        = set(string)
  default     = []
}

variable "publisher_members" {
  description = "Image publisher IAM members. Use federated principals or impersonated service accounts."
  type        = set(string)
  default     = []
}

variable "github_publisher" {
  description = "Optional GitHub Actions identity allowed to publish images from one repository and ref."
  type = object({
    owner_id      = string
    repository_id = string
    ref           = optional(string, "refs/heads/main")
  })
  default = null

  validation {
    condition = var.github_publisher == null ? true : (
      can(regex("^[0-9]+$", var.github_publisher.owner_id)) &&
      can(regex("^[0-9]+$", var.github_publisher.repository_id)) &&
      can(regex("^refs/(heads|tags)/[A-Za-z0-9._/-]+$", var.github_publisher.ref))
    )
    error_message = "Use numeric GitHub owner and repository IDs and a full branch or tag ref."
  }
}
