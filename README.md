# Serverless file ingest on AWS, built with Terraform

[![ci](https://github.com/saminista7/terraform-serverless-ingest/actions/workflows/ci.yml/badge.svg)](https://github.com/saminista7/terraform-serverless-ingest/actions/workflows/ci.yml)

Someone drops a CSV of orders into an S3 bucket. A few seconds later the rows are in DynamoDB. If the file is broken, nothing is written, the file is retried, and after that it waits in a dead letter queue with an alarm on it.

That is a common small pipeline, and it is easy to build one that works on the happy path. This repository is about the rest: what happens when a file arrives twice, when one file in a batch is bad, and how you know the infrastructure code does what it says. All of it is tested in CI by creating the whole pipeline, pushing real files through it, and tearing it down.

```
S3 bucket ──event──▶ SQS queue ──batch──▶ Lambda ──▶ DynamoDB
                        │
                        └── after 3 failed tries ──▶ dead letter queue ──▶ alarm
```

## What gets tested on every push

**Static checks** (about 50 seconds)
- `terraform fmt` and `terraform validate` for every environment
- tflint with the AWS rules, and every variable and output must be documented
- checkov policy scan: 78 checks pass. The ones I chose not to follow are listed in [.checkov.yaml](.checkov.yaml), each with the reason.

**Unit tests** for the Lambda, with AWS faked in-process by moto (11 tests, 2 seconds)

**End to end** against [LocalStack](https://github.com/localstack/localstack), an AWS emulator running in the CI runner:

1. `terraform apply` creates all 19 resources
2. A good file is uploaded and its 3 rows appear in DynamoDB
3. The same file is uploaded again and the row count stays at 3
4. Files with the wrong name or folder are ignored
5. A bad file is uploaded. It is retried, lands in the dead letter queue, and none of its rows are written, not even the valid first one
6. Encryption, versioning, the public access block, the alarms and the batch failure setting are checked through the AWS API
7. A second `terraform plan` must show no changes
8. `terraform destroy` must leave an empty state

## Decisions worth explaining

**Why a queue between S3 and Lambda.** S3 can call Lambda directly, but then retries and failures are hard to see and control. With SQS in the middle, a failed file is retried a set number of times and then moved to a dead letter queue where it can be inspected and replayed.

**A file is all or nothing.** The function validates every row before writing any. A file with one bad row writes nothing. Half-loaded files are much harder to clean up than rejected ones.

**Writes are idempotent.** SQS delivers at least once, so the same file can arrive twice. Each row is written with a condition that the order does not already exist, so a second delivery changes nothing.

**One bad file does not punish the good ones.** The function reports which messages in a batch failed (`ReportBatchItemFailures`). Only those are retried. Without this, one bad file would cause every file in the batch to be processed again.

**Permissions are narrow.** The function can read its queue, read objects under `incoming/` in its bucket, put items into its table, and write to its own log group. No statement uses a wildcard resource. The queue only accepts messages from this bucket in this account.

**Timeouts are tied together.** The queue's visibility timeout is derived from the Lambda timeout (six times, as AWS recommends), so changing one cannot silently break the other.

**Three alarms, one for each way it fails.** Something is in the dead letter queue. The function is throwing errors. The oldest message in the queue keeps getting older.

## Two things the tests caught

- checkov flagged that incomplete multipart uploads were only being cleaned up under one prefix. Abandoned uploads anywhere else in the bucket would have been billed forever. The rule now covers the whole bucket.
- The first drift check failed, which is how I found that LocalStack does not store tags on CloudWatch alarms. Instead of turning the check off, [scripts/check_drift.py](scripts/check_drift.py) allows that one known difference and fails on anything else.

## Layout

```
modules/ingest_pipeline/   the reusable module (bucket, queues, table, function, IAM, alarms)
envs/local/                the module applied to LocalStack, used by CI
envs/dev/                  the module on real AWS, with remote state and an SNS topic for alarms
lambda/handler.py          the function
tests/unit/                moto tests
tests/integration/         the end to end test
```

## Run it yourself

You need Docker, Terraform 1.6 or newer and Python 3.12.

```
pip install -r requirements-dev.txt
make unit          # fast tests, no Docker

make localstack    # start the emulator
make apply         # create everything
make test          # push files through it
make plan          # should report no drift
make destroy
```

To use it on a real account, copy `envs/dev/backend.hcl.example` to `backend.hcl`, fill in your state bucket, and run `terraform init -backend-config=backend.hcl` inside `envs/dev`.

## Limits

- The end to end test runs against an emulator, not AWS. It proves the Terraform is valid, the wiring is right and the function behaves. It cannot prove IAM policies are enforced the way AWS enforces them, because LocalStack does not enforce IAM by default.
- I have not applied `envs/dev` to a real account from this repository. CI validates and lints it only.
- The local environment pins the AWS provider to 5.80.0, because newer releases wait on an S3 lifecycle field that this LocalStack version does not return.
