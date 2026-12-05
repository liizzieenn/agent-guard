"""ყველა კომპონენტის საერთო Pydantic მოდელები."""
from pydantic import BaseModel, ConfigDict, Field


class Money(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_minor: int = Field(ge=0, description="თეთრი (1₾ = 100)")
    currency: str = "GEL"


class Signature(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alg: str = "HS256"
    kid: str
    value: str
