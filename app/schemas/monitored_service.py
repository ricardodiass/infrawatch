from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class MonitoredServiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    url: HttpUrl
    is_active: bool = True
    interval_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Service name cannot be empty.")

        return value

    @field_validator("url")
    @classmethod
    def reject_url_credentials(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password:
            raise ValueError("URL credentials are not allowed.")

        return value


class MonitoredServiceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: HttpUrl | None = None
    is_active: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=1, le=3600)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("Service name cannot be empty.")

        return value.strip()

    @field_validator("url")
    @classmethod
    def reject_url_credentials(cls, value: HttpUrl | None) -> HttpUrl:
        if value is None:
            raise ValueError("URL cannot be null.")

        if value.username or value.password:
            raise ValueError("URL credentials are not allowed.")

        return value

    @field_validator("is_active", "interval_seconds")
    @classmethod
    def reject_null_values(cls, value):
        if value is None:
            raise ValueError("Field cannot be null.")

        return value


class MonitoredServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    is_active: bool
    interval_seconds: int
