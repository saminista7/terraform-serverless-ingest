"""Unit tests. AWS is faked in-process with moto, so these run in a second with no network."""

import json
import pathlib
import sys

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(pathlib.Path(__file__).parents[2] / "lambda"))
DATA = pathlib.Path(__file__).parents[1] / "data"
BUCKET, TABLE = "test-uploads", "test-orders"


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setenv("TABLE_NAME", TABLE)
    with mock_aws():
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket=BUCKET)
        boto3.client("dynamodb").create_table(
            TableName=TABLE, BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "order_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "order_id", "AttributeType": "S"}],
        )
        import handler
        handler._s3 = handler._table = None   # fresh clients inside the mock
        yield s3, boto3.resource("dynamodb").Table(TABLE), handler


def sqs_record(message_id: str, key: str) -> dict:
    body = {"Records": [{"s3": {"bucket": {"name": BUCKET}, "object": {"key": key}}}]}
    return {"messageId": message_id, "body": json.dumps(body)}


def upload(s3, key: str, name: str):
    s3.put_object(Bucket=BUCKET, Key=key, Body=(DATA / name).read_bytes())


def test_good_file_is_written(aws):
    s3, table, handler = aws
    upload(s3, "incoming/good.csv", "good.csv")
    result = handler.handler({"Records": [sqs_record("m1", "incoming/good.csv")]}, None)
    assert result == {"batchItemFailures": []}
    assert table.scan()["Count"] == 3
    assert table.get_item(Key={"order_id": "A-1003"})["Item"]["quantity"] == 10


def test_same_file_twice_changes_nothing(aws):
    s3, table, handler = aws
    upload(s3, "incoming/good.csv", "good.csv")
    event = {"Records": [sqs_record("m1", "incoming/good.csv")]}
    handler.handler(event, None)
    first = table.get_item(Key={"order_id": "A-1001"})["Item"]["ingested_at"]
    assert handler.handler(event, None) == {"batchItemFailures": []}
    assert table.scan()["Count"] == 3
    assert table.get_item(Key={"order_id": "A-1001"})["Item"]["ingested_at"] == first


def test_bad_file_writes_nothing_and_is_reported(aws):
    s3, table, handler = aws
    upload(s3, "incoming/bad.csv", "bad.csv")
    result = handler.handler({"Records": [sqs_record("m1", "incoming/bad.csv")]}, None)
    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert table.scan()["Count"] == 0   # the valid first row was not written either


def test_one_bad_file_does_not_fail_the_batch(aws):
    s3, table, handler = aws
    upload(s3, "incoming/good.csv", "good.csv")
    upload(s3, "incoming/bad.csv", "bad.csv")
    result = handler.handler({"Records": [
        sqs_record("good", "incoming/good.csv"),
        sqs_record("bad", "incoming/bad.csv"),
    ]}, None)
    assert result == {"batchItemFailures": [{"itemIdentifier": "bad"}]}
    assert table.scan()["Count"] == 3


def test_missing_object_is_reported(aws):
    _, _, handler = aws
    result = handler.handler({"Records": [sqs_record("m1", "incoming/nope.csv")]}, None)
    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_keys_with_spaces_are_decoded(aws):
    s3, table, handler = aws
    upload(s3, "incoming/march orders.csv", "good.csv")
    result = handler.handler({"Records": [sqs_record("m1", "incoming/march+orders.csv")]}, None)
    assert result == {"batchItemFailures": []}
    assert table.scan()["Count"] == 3


def test_s3_test_event_is_ignored(aws):
    _, _, handler = aws
    record = {"messageId": "m1", "body": json.dumps({"Event": "s3:TestEvent"})}
    assert handler.handler({"Records": [record]}, None) == {"batchItemFailures": []}


@pytest.mark.parametrize("text, reason", [
    ("order_id,item\nA,b\n", "missing columns"),
    ("order_id,item,quantity\n", "no rows"),
    ("order_id,item,quantity\nA,b,0\n", "positive"),
    ("order_id,item,quantity\n,b,1\n", "required"),
])
def test_validation_messages(aws, text, reason):
    _, _, handler = aws
    with pytest.raises(handler.InvalidFile, match=reason):
        handler.parse_orders(text)
