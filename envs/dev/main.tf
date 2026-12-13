# Dev environment on real AWS. CI validates and lints this but never applies it:
# I do not keep AWS credentials in this repository.
#
#   terraform init -backend-config=backend.hcl
#   terraform plan

terraform {
  required_version = ">= 1.6"

  # Remote state with locking. Bucket, key and lock table come from backend.hcl
  # so the same code can be pointed at a different account.
  backend "s3" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

variable "region" {
  description = "AWS region."
  type        = string
  default     = "ap-southeast-1"
}

variable "alert_email" {
  description = "Address that receives alarm notifications."
  type        = string
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Repository = "terraform-serverless-ingest"
    }
  }
}

resource "aws_sns_topic" "alerts" {
  name              = "orders-dev-alerts"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

module "ingest" {
  source = "../../modules/ingest_pipeline"

  project     = "orders"
  environment = "dev"

  reserved_concurrency = 5
  alarm_topic_arn      = aws_sns_topic.alerts.arn
}

output "bucket_name" {
  description = "Upload bucket."
  value       = module.ingest.bucket_name
}
