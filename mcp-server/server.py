import logging
import os
import sys
from typing import Any

import boto3
from mcp.server.fastmcp import FastMCP

# MCP stdio servers must log to stderr so stdout remains reserved for JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pulsopay-mcp")

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
TABLE_NAME = os.environ.get("TABLE_NAME", "PeyCodiTransactions")
AWS_API_URL = os.environ.get("AWS_API_URL", "").rstrip("/")
DEFAULT_STORE_ID = os.environ.get("DEFAULT_STORE_ID", "default-store")
WC_CALLBACK_URL = os.environ.get("WC_CALLBACK_URL", "")
TRADITIONAL_FEE_RATE = 0.035

mcp = FastMCP("pulsopay")


def get_table() -> Any:
    """Return the DynamoDB Table resource for PeyCodiTransactions."""
    return boto3.resource("dynamodb", region_name=AWS_REGION).Table(TABLE_NAME)


if __name__ == "__main__":
    logger.info("Starting PulsoPay MCP server (table=%s, region=%s)", TABLE_NAME, AWS_REGION)
    mcp.run()
