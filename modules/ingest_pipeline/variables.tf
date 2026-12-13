variable "project" {
  description = "Short project name, used as a prefix for every resource."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "Use 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "environment" {
  description = "Environment name, for example local, dev or prod."
  type        = string

  validation {
    condition     = contains(["local", "dev", "staging", "prod"], var.environment)
    error_message = "Must be one of: local, dev, staging, prod."
  }
}

variable "tags" {
  description = "Extra tags added to every resource."
  type        = map(string)
  default     = {}
}

variable "force_destroy" {
  description = "Allow terraform destroy to delete a non-empty upload bucket. Only for throwaway environments."
  type        = bool
  default     = false
}

variable "deletion_protection" {
  description = "Protect the DynamoDB table from deletion."
  type        = bool
  default     = true
}

variable "upload_retention_days" {
  description = "Days to keep raw uploads before they expire."
  type        = number
  default     = 30
}

variable "lambda_timeout_seconds" {
  description = "Lambda timeout. The queue visibility timeout is derived from it (6x, as AWS recommends)."
  type        = number
  default     = 30
}

variable "lambda_memory_mb" {
  description = "Lambda memory size in MB."
  type        = number
  default     = 256
}

variable "reserved_concurrency" {
  description = "Cap on concurrent Lambda executions, to protect the table. -1 means no cap."
  type        = number
  default     = -1
}

variable "batch_size" {
  description = "Maximum SQS messages handed to one Lambda invocation."
  type        = number
  default     = 5
}

variable "max_receive_count" {
  description = "How many times a message is tried before it moves to the dead letter queue."
  type        = number
  default     = 3
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the Lambda."
  type        = number
  default     = 30
}

variable "oldest_message_alarm_seconds" {
  description = "Alarm when the oldest queued message is older than this."
  type        = number
  default     = 900
}

variable "alarm_topic_arn" {
  description = "SNS topic that receives alarm notifications. Leave null to create alarms without actions."
  type        = string
  default     = null
}
