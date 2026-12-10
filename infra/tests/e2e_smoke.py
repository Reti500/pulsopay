#!/usr/bin/env python3
"""Live E2E smoke test for Phase 5.1 against deployed AWS API Gateway + PEY API."""

import hashlib
import hmac
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_AWS_API_URL = "https://baffg30si5.execute-api.us-east-1.amazonaws.com"


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _build_ssl_context() -> ssl.SSLContext:
    """Use certifi or macOS system CA bundle so TLS verification succeeds cleanly."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    system_ca = Path("/etc/ssl/cert.pem")
    if system_ca.is_file():
        return ssl.create_default_context(cafile=str(system_ca))
    return ssl.create_default_context()


def _request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data = None
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url=url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=20, context=_build_ssl_context()) as resp:
            return resp.getcode(), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        try:
            parsed = json.loads(body_text)
        except json.JSONDecodeError:
            parsed = {"raw_body": body_text}
        return exc.code, parsed


def _sign_hmac(message: str, secret: str) -> dict[str, str]:
    ts = str(int(time.time()))
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{ts}.{message}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        "X-PulsoPay-Timestamp": ts,
        "X-PulsoPay-Signature": sig,
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent.parent
    _load_env_file(repo_root / "infra" / ".env")
    _load_env_file(repo_root / "mcp-server" / ".env")

    aws_api_url = os.environ.get("AWS_API_URL", DEFAULT_AWS_API_URL).strip().rstrip("/")
    pey_api_key = os.environ.get("PEY_API_KEY", "").strip()
    wc_shared_secret = os.environ.get("WC_SHARED_SECRET", "").strip()
    demo_secret = os.environ.get("DEMO_SIMULATE_SECRET", "").strip()
    wc_callback_url = os.environ.get(
        "WC_CALLBACK_URL", "https://buildershop.softwaregambit.com/wc-api/pey_codi_webhook"
    ).strip()
    store_id = os.environ.get("E2E_STORE_ID", "e2e-test").strip()

    if not pey_api_key:
        print("ERROR: PEY_API_KEY is required in environment, infra/.env, or mcp-server/.env")
        return 1
    if not wc_shared_secret:
        print("ERROR: WC_SHARED_SECRET is required in environment or infra/.env")
        return 1

    order_id = f"e2e-{int(time.time())}"
    print(f"[1/4] POST {aws_api_url}/charges (store_id={store_id}, order_id={order_id}, 10.00 MXN)")
    charge_payload = {
        "store_id": store_id,
        "order_id": order_id,
        "amount_cents": 1000,
        "type": "qr",
        "wc_callback_url": wc_callback_url,
        "pey_api_key": pey_api_key,
        "concept": f"E2E PulsoPay #{order_id}",
    }
    raw_charge_body = json.dumps(charge_payload)
    req_headers = {"Content-Type": "application/json", **_sign_hmac(raw_charge_body, wc_shared_secret)}
    req = urllib.request.Request(
        url=f"{aws_api_url}/charges",
        data=raw_charge_body.encode("utf-8"),
        method="POST",
        headers={"Accept": "application/json", **req_headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=20, context=_build_ssl_context()) as resp:
            status_code = resp.getcode()
            charge_resp = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        charge_resp = json.loads(exc.read().decode("utf-8", errors="replace") or "{}")
    print(f" -> HTTP {status_code}: keys={sorted(list(charge_resp.keys()))}")
    if status_code != 201:
        print(" -> Response:", json.dumps(charge_resp, ensure_ascii=False))
        return 1

    pey_reference = charge_resp["pey_reference"]
    pey_raw = charge_resp.get("pey_raw") or {}
    print(f" -> pey_reference={pey_reference}, pey_raw_keys={sorted(list(pey_raw.keys()))}")

    print(f"[2/4] GET {aws_api_url}/charges/{pey_reference}")
    status_code, status_resp = _request_json(
        "GET", f"{aws_api_url}/charges/{urllib.parse.quote(pey_reference)}"
    )
    print(f" -> HTTP {status_code}: status={status_resp.get('status')}, remaining={status_resp.get('remaining_seconds')}s")
    if status_code != 200 or status_resp.get("status") != "PENDING":
        print(" -> Unexpected status response:", json.dumps(status_resp, ensure_ascii=False))
        return 1

    if demo_secret:
        print(f"[3/4] POST {aws_api_url}/dev/simulate-webhook")
        status_code, sim_resp = _request_json(
            "POST",
            f"{aws_api_url}/dev/simulate-webhook",
            payload={"pey_reference": pey_reference},
            headers={"X-Demo-Secret": demo_secret},
        )
        print(f" -> HTTP {status_code}: {json.dumps(sim_resp, ensure_ascii=False)}")
        if status_code != 200 or sim_resp.get("status") != "PAID":
            return 1
    else:
        print("[3/4] SKIPPED simulate-webhook (DEMO_SIMULATE_SECRET not set)")

    print(f"[4/4] GET {aws_api_url}/metrics/savings?store_id={store_id}")
    status_code, metrics_resp = _request_json(
        "GET",
        f"{aws_api_url}/metrics/savings?store_id={urllib.parse.quote(store_id)}",
        headers=_sign_hmac(f"GET:/metrics/savings:{store_id}", wc_shared_secret),
    )
    print(f" -> HTTP {status_code}: {json.dumps(metrics_resp, ensure_ascii=False)}")
    if status_code != 200:
        return 1

    print("E2E 5.1 smoke test PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
