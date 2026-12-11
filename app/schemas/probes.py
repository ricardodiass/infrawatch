from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, computed_field


class ProbeErrorKind(StrEnum):
    TIMEOUT = "timeout"
    TLS = "tls_error"
    CONNECTION = "connection_error"
    REQUEST = "request_error"
    POLICY = "policy_error"


class ProbeResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    reachable: bool
    status_code: int | None = Field(default=None, ge=100, le=599)
    latency_ms: float = Field(ge=0)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error: ProbeErrorKind | None = None
    tls_certificate_check_success: bool | None = None
    tls_certificate_expiry: datetime | None = None

    @computed_field
    @property
    def healthy(self) -> bool:
        """Return whether the HTTP status indicates a healthy service."""
        return (
            self.reachable
            and self.status_code is not None
            and 200 <= self.status_code < 400
        )
