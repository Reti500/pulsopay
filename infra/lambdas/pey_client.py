import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_PEY_API_BASE_URL = "https://api.pey.mx"

# Confirmado en prueba real POST /codi/qr -> {"id", "qrString"}
PEY_RESPONSE_REFERENCE_KEYS = ("id", "transactionId", "codiQrId", "reference")
PEY_RESPONSE_QR_KEYS = ("qrString", "qrCode", "qr", "qrData", "qrImage", "data")
PEY_RESPONSE_DEEPLINK_KEYS = ("deepLink", "deeplink", "url", "paymentUrl")

_TEN_DIGIT_PHONE_RE = re.compile(r"^\d{10}$")


class PeyApiError(Exception):
    """Error returned by the PEY API or transport layer."""

    def __init__(self, status_code: int, message: str, response_body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.response_body = response_body


def _first_present(data: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """Return the first non-empty value found in data for the candidate keys."""
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None


def _sanitize_num_ref(num_ref: str | None) -> str | None:
    """Format numRef per CoDi/PEY rules: digits only, maximum 7 digits."""
    if not num_ref:
        return None
    digits = re.sub(r"\D", "", str(num_ref))
    if not digits:
        return None
    return digits[-7:]


class PeyClient:
    """Reusable HTTP client for the PEY CoDi API (https://docs.pey.mx)."""

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        timeout_seconds: int = 10,
    ) -> None:
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise ValueError("PEY api_key must not be empty")

        resolved_base = (base_url or os.environ.get("PEY_API_BASE_URL") or DEFAULT_PEY_API_BASE_URL).strip()
        self.api_key = cleaned_key
        self.base_url = resolved_base.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def create_qr_charge(
        self,
        amount_mxn: float,
        concept: str,
        expiration_seconds: int = 600,
        num_ref: str | None = None,
        bank_account_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a dynamic CoDi QR charge via POST /codi/qr."""
        if amount_mxn <= 0:
            raise ValueError("amount_mxn must be greater than 0")
        if not concept or not concept.strip():
            raise ValueError("concept must not be empty")

        payload: dict[str, Any] = {
            "amount": round(float(amount_mxn), 2),
            "concept": concept.strip(),
            "expiration": int(expiration_seconds),
        }
        clean_num_ref = _sanitize_num_ref(num_ref)
        if clean_num_ref:
            payload["numRef"] = clean_num_ref
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata is not None:
            payload["metadata"] = metadata

        raw_response = self._post("/codi/qr", payload)
        return self._normalize_charge_response(raw_response, charge_type="qr")

    def create_push_charge(
        self,
        amount_mxn: float,
        phone: str,
        concept: str | None = None,
        expiration_seconds: int = 600,
        num_ref: str | None = None,
        bank_account_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a CoDi push notification charge via POST /codi/pn."""
        if amount_mxn <= 0:
            raise ValueError("amount_mxn must be greater than 0")

        normalized_phone = re.sub(r"\D", "", phone or "")
        if not _TEN_DIGIT_PHONE_RE.match(normalized_phone):
            raise ValueError("phone must be a 10-digit Mexican mobile number")

        payload: dict[str, Any] = {
            "amount": round(float(amount_mxn), 2),
            "phoneNumber": normalized_phone,
            "expiration": int(expiration_seconds),
        }
        if concept and concept.strip():
            payload["concept"] = concept.strip()
        clean_num_ref = _sanitize_num_ref(num_ref)
        if clean_num_ref:
            payload["numRef"] = clean_num_ref
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata is not None:
            payload["metadata"] = metadata

        raw_response = self._post("/codi/pn", payload)
        return self._normalize_charge_response(raw_response, charge_type="push")

    def _normalize_charge_response(
        self, raw_response: dict[str, Any], charge_type: str
    ) -> dict[str, Any]:
        """Normalize PEY charge fields while preserving the raw payload."""
        return {
            "pey_reference": _first_present(raw_response, PEY_RESPONSE_REFERENCE_KEYS),
            "qr_data": _first_present(raw_response, PEY_RESPONSE_QR_KEYS),
            "deep_link": _first_present(raw_response, PEY_RESPONSE_DEEPLINK_KEYS),
            "charge_type": charge_type,
            "raw": raw_response,
        }

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Execute an authenticated POST JSON request against the PEY API."""
        url = f"{self.base_url}{path}"
        body_bytes = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url=url,
            data=body_bytes,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

        logger.info(
            json.dumps(
                {
                    "event": "pey_api_request",
                    "method": "POST",
                    "url": url,
                    "has_num_ref": "numRef" in payload,
                }
            )
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                status_code = response.getcode()
                raw_text = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            logger.error(
                json.dumps(
                    {
                        "event": "pey_api_http_error",
                        "url": url,
                        "status_code": exc.code,
                    }
                )
            )
            raise PeyApiError(
                status_code=exc.code,
                message=f"PEY API returned HTTP {exc.code}",
                response_body=error_body,
            ) from exc
        except urllib.error.URLError as exc:
            logger.error(
                json.dumps(
                    {
                        "event": "pey_api_network_error",
                        "url": url,
                        "reason": str(exc.reason),
                    }
                )
            )
            raise PeyApiError(
                status_code=502,
                message=f"Failed to reach PEY API: {exc.reason}",
            ) from exc

        logger.info(
            json.dumps(
                {
                    "event": "pey_api_response",
                    "url": url,
                    "status_code": status_code,
                }
            )
        )

        if not raw_text.strip():
            return {}

        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise PeyApiError(
                status_code=502,
                message="PEY API returned invalid JSON",
                response_body=raw_text,
            ) from exc

        if not isinstance(parsed, dict):
            raise PeyApiError(
                status_code=502,
                message="PEY API returned unexpected JSON structure",
                response_body=raw_text,
            )

        return parsed
