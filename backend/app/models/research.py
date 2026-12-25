"""Manually reviewed organization research; no inferred score or outreach."""
from datetime import date
import ipaddress
import re
from typing import Annotated
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
EvidenceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1200)]
PublicLink = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2048)]


def public_link(value: str) -> str:
    # These links are stored, never requested. Reject common local/private URLs,
    # credentials and tracking/access tokens. This is not DNS verification.
    if any(ord(c) < 33 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValueError("Use a public business web URL without whitespace")
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        port = parts.port
    except (ValueError, UnicodeError):
        raise ValueError("Invalid public business URL") from None
    if parts.scheme not in ("https", "http") or parts.username is not None or parts.password is not None:
        raise ValueError("Use HTTP(S) without embedded credentials")
    if (parts.query or parts.fragment or "?" in value or "#" in value or
            port not in (None, 80 if parts.scheme == "http" else 443)):
        raise ValueError("Use a clean public page URL without query, fragment or nonstandard port")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Use a public business domain, not an IP address")
    labels = host.split(".")
    if len(labels) < 2 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels):
        raise ValueError("Use a public business domain")
    if labels[-1] in {"localhost", "local", "internal", "lan", "home", "test", "invalid", "onion", "arpa"} or labels[-1].isdigit():
        raise ValueError("Use a public business domain")
    return urlunsplit((parts.scheme, host, parts.path or "/", "", ""))


class ManualResearchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Label
    location: Label
    category: Label
    source_url: PublicLink
    observed_on: date
    observation: EvidenceText
    proposed_service: EvidenceText
    benefit_hypothesis: EvidenceText
    contact_page_url: PublicLink | None = None
    reviewed_public_business_record: StrictBool

    @field_validator("observed_on", mode="before")
    @classmethod
    def validate_observed_on(cls, value):
        # HTTP JSON carries a date string, not a Python date object.
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use YYYY-MM-DD observation date")
        parsed = date.fromisoformat(value)
        if parsed > date.today():
            raise ValueError("Observation cannot be in the future")
        return parsed

    @field_validator("source_url", "contact_page_url")
    @classmethod
    def validate_links(cls, value):
        return public_link(value) if value is not None else None

    @field_validator("name", "location", "category", "observation", "proposed_service", "benefit_hypothesis")
    @classmethod
    def reject_controls(cls, value):
        if any(ord(c) < 32 and c not in "\n\t" or ord(c) == 127 for c in value):
            raise ValueError("Control characters are not allowed")
        return value

    @field_validator("reviewed_public_business_record")
    @classmethod
    def require_review(cls, value):
        if value is not True:
            raise ValueError("A reviewed public organization record is required")
        return value


class ManualResearchCorrection(ManualResearchCreate):
    # Keep the revision explicit and JSON-safe, never infer the latest version.
    expected_revision: Annotated[int, Field(ge=1, le=9007199254740991)]
