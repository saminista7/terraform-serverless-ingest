# Local environment: the same module, applied to LocalStack instead of AWS.
# This is what the CI integration test runs against.

terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # Pinned exactly: newer 5.x releases wait on S3 lifecycle fields that LocalStack 4.0 does not echo back.
      version = "5.80.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region                      = "us-east-1"
  access_key                  = "test"
  secret_key                  = "test"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  s3_use_path_style           = true

  endpoints {
    cloudwatch = "http://localhost:4566"
    dynamodb   = "http://localhost:4566"
    iam        = "http://localhost:4566"
    lambda     = "http://localhost:4566"
    logs       = "http://localhost:4566"
    s3         = "http://localhost:4566"
    sqs        = "http://localhost:4566"
    sts        = "http://localhost:4566"
  }
}

module "ingest" {
  source = "../../modules/ingest_pipeline"

  project     = "orders"
  environment = "local"

  # Throwaway environment: allow a clean destroy, and fail fast so the
  # dead letter path can be tested in under a minute.
  force_destroy          = true
  deletion_protection    = false
  lambda_timeout_seconds = 5
  max_receive_count      = 2
}

output "bucket_name" {
  description = "Upload bucket."
  value       = module.ingest.bucket_name
}

output "queue_url" {
  description = "Ingest queue URL."
  value       = module.ingest.queue_url
}

output "dlq_url" {
  description = "Dead letter queue URL."
  value       = module.ingest.dlq_url
}

output "table_name" {
  description = "Orders table."
  value       = module.ingest.table_name
}

output "function_name" {
  description = "Ingest function."
  value       = module.ingest.function_name
}

output "alarm_names" {
  description = "CloudWatch alarms."
  value       = module.ingest.alarm_names
}
