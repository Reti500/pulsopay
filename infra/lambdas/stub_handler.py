import json
import logging
import os
from typing import Any

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Minimal Phase 1 stub handler for HTTP API Gateway route verification."""
    route_name = os.environ.get("ROUTE_NAME", "unknown")
    table_name = os.environ.get("TABLE_NAME", "")

    logger.info(
        json.dumps(
            {
                "event": "stub_invoked",
                "route": route_name,
                "table_name": table_name,
                "rawPath": event.get("rawPath"),
            }
        )
    )

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(
            {
                "status": "ok",
                "phase": 1,
                "route": route_name,
                "table_name": table_name,
            }
        ),
    }
