"""Ingest uploaded order files.

Flow: a CSV lands in S3 -> S3 sends an event to SQS -> this function receives a batch of
those events, reads each file, validates it, and writes the rows to DynamoDB.

Rules it follows:
  * A file is all or nothing. Every row is validated before anything is written.
  * Writes are idempotent. SQS delivers at least once, so the same file can arrive twice;
    a conditional put means the second delivery changes nothing.
  * Failures are reported per message. A bad file is retried and ends up in the dead letter
    queue without forcing the good files in the same batch to be processed again.
"""

import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from botocore.exceptions import ClientError

log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

REQUIRED_COLUMNS = {"order_id", "item", "quantity"}

_s3 = None
_table = None


def _clients():
    """Create clients once per container, and lazily so tests can set up their mocks first."""
    global _s3, _table
    if _s3 is None:
        _s3 = boto3.client("s3")
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _s3, _table


class InvalidFile(Exception):
    pass


def parse_orders(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
    if missing:
        raise InvalidFile(f"missing columns: {sorted(missing)}")

    orders = []
    for line, row in enumerate(reader, start=2):
        order_id = (row["order_id"] or "").strip()
        item = (row["item"] or "").strip()
        try:
            quantity = int(row["quantity"])
        except (TypeError, ValueError):
            raise InvalidFile(f"line {line}: quantity is not a whole number") from None
        if not order_id or not item:
            raise InvalidFile(f"line {line}: order_id and item are required")
        if quantity <= 0:
            raise InvalidFile(f"line {line}: quantity must be positive")
        orders.append({"order_id": order_id, "item": item, "quantity": quantity})

    if not orders:
        raise InvalidFile("file has no rows")
    return orders


def process_object(bucket: str, key: str) -> dict:
    s3, table = _clients()
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8-sig")
    orders = parse_orders(body)   # validate everything before writing anything

    written = skipped = 0
    now = datetime.now(timezone.utc).isoformat()
    for order in orders:
        try:
            table.put_item(
                Item={**order, "source_key": key, "ingested_at": now},
                ConditionExpression="attribute_not_exists(order_id)",
            )
            written += 1
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            skipped += 1   # already ingested by an earlier delivery
    return {"written": written, "skipped": skipped}


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        message_id = record["messageId"]
        try:
            body = json.loads(record["body"])
            if body.get("Event") == "s3:TestEvent":   # sent once when the notification is created
                continue
            for s3_record in body.get("Records", []):
                bucket = s3_record["s3"]["bucket"]["name"]
                key = unquote_plus(s3_record["s3"]["object"]["key"])
                result = process_object(bucket, key)
                log.info(json.dumps({"event": "file_ingested", "key": key, **result}))
        except Exception as e:
            log.error(json.dumps({"event": "file_failed", "message_id": message_id,
                                  "error_type": type(e).__name__, "error": str(e)}))
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}
