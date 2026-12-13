output "bucket_name" {
  description = "Upload bucket. Files go under incoming/ and must end in .csv."
  value       = aws_s3_bucket.uploads.bucket
}

output "queue_url" {
  description = "URL of the ingest queue."
  value       = aws_sqs_queue.ingest.url
}

output "dlq_url" {
  description = "URL of the dead letter queue."
  value       = aws_sqs_queue.dlq.url
}

output "table_name" {
  description = "DynamoDB table that holds the orders."
  value       = aws_dynamodb_table.orders.name
}

output "function_name" {
  description = "Name of the ingest Lambda function."
  value       = aws_lambda_function.ingest.function_name
}

output "alarm_names" {
  description = "Names of the CloudWatch alarms."
  value = [
    aws_cloudwatch_metric_alarm.dlq_not_empty.alarm_name,
    aws_cloudwatch_metric_alarm.lambda_errors.alarm_name,
    aws_cloudwatch_metric_alarm.queue_backlog.alarm_name,
  ]
}
