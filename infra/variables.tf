variable "site_bucket_name" {
  type        = string
  default     = "jazzdos-fire-exposure-site"
  description = "Private bucket holding the static site served at /."
}

variable "backup_bucket_name" {
  type        = string
  default     = "jazzdos-fire-exposure-backup"
  description = "Private versioned off-site backup bucket."
}

variable "alert_email" {
  type        = string
  description = "Address that receives alerts. Pass with TF_VAR_alert_email; never commit an address."

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+$", var.alert_email))
    error_message = "alert_email must look like an email address."
  }
}
