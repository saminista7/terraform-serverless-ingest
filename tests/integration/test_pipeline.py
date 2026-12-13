"""End to end test against the infrastructure Terraform just created.

Nothing here is mocked by the test: it uploads real objects and waits for the real
S3 -> SQS -> Lambda -> DynamoDB chain to do its work.
"""

import json
import os
import pathlib
import time

import boto3
import pytest

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566")
DATA = pathlib.Path(__file__).parents[1] / "data"
OUT = json.loads(pathlib.Path(os.environ.get("TF_OUTPUTS", "outputs.json")).read_text())
out = {k: v["value"] for k, v in OUT.items()}


def client(name):
    return boto3.client(name, endpoint_url=ENDPOINT, region_name="us-east-1",
                        aws_access_key_id="test", aws_secret_access_key="test")


s3, sqs, ddb, cw, lam = (client(n) for n in ("s3", "sqs", "dynamodb", "cloudwatch", "lambda"))


def wait_for(check, timeout, what):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(2)
    pytest.fail(f"timed out after {timeout}s waiting for {what}")


def row_count():
    return ddb.scan(TableName=out["table_name"], Select="COUNT")["Count"]


def queue_depth(url):
    attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[
        "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    return int(attrs["ApproximateNumberOfMessages"]) + int(attrs["ApproximateNumberOfMessagesNotVisible"])


def test_1_good_file_reaches_the_table():
    s3.upload_file(str(DATA / "good.csv"), out["bucket_name"], "incoming/good.csv")
    wait_for(lambda: row_count() == 3, 180, "3 rows in DynamoDB")
    item = ddb.get_item(TableName=out["table_name"], Key={"order_id": {"S": "A-1002"}})["Item"]
    assert item["item"]["S"] == "monitor"
    assert item["source_key"]["S"] == "incoming/good.csv"


def test_2_uploading_the_same_file_again_adds_nothing():
    s3.upload_file(str(DATA / "good.csv"), out["bucket_name"], "incoming/good-again.csv")
    time.sleep(5)
    wait_for(lambda: queue_depth(out["queue_url"]) == 0, 90, "the queue to drain")
    assert row_count() == 3


def test_3_files_outside_the_filter_are_ignored():
    s3.upload_file(str(DATA / "good.csv"), out["bucket_name"], "incoming/notes.txt")
    s3.upload_file(str(DATA / "good.csv"), out["bucket_name"], "archive/old.csv")
    time.sleep(5)
    assert queue_depth(out["queue_url"]) == 0


def test_4_bad_file_ends_up_in_the_dead_letter_queue():
    s3.upload_file(str(DATA / "bad.csv"), out["bucket_name"], "incoming/bad.csv")
    wait_for(lambda: queue_depth(out["dlq_url"]) == 1, 240, "the bad file to reach the DLQ")
    message = sqs.receive_message(QueueUrl=out["dlq_url"], WaitTimeSeconds=5)["Messages"][0]
    key = json.loads(message["Body"])["Records"][0]["s3"]["object"]["key"]
    assert key == "incoming/bad.csv"
    assert row_count() == 3          # not even the valid first row of the bad file was written
    assert queue_depth(out["queue_url"]) == 0


def test_5_security_settings_are_applied():
    block = s3.get_public_access_block(Bucket=out["bucket_name"])["PublicAccessBlockConfiguration"]
    assert all(block.values())
    enc = s3.get_bucket_encryption(Bucket=out["bucket_name"])
    assert enc["ServerSideEncryptionConfiguration"]["Rules"]
    assert s3.get_bucket_versioning(Bucket=out["bucket_name"])["Status"] == "Enabled"


def test_6_alarms_and_event_mapping_exist():
    names = {a["AlarmName"] for a in cw.describe_alarms()["MetricAlarms"]}
    assert set(out["alarm_names"]) <= names
    mapping = lam.list_event_source_mappings(FunctionName=out["function_name"])["EventSourceMappings"][0]
    assert mapping["FunctionResponseTypes"] == ["ReportBatchItemFailures"]
