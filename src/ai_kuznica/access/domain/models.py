from dataclasses import dataclass, field
from enum import StrEnum
from hmac import compare_digest


class Profile(StrEnum):
    EMPLOYEE = "employee"
    SPECIALIST = "specialist"


@dataclass(frozen=True)
class Principal:
    session_id: str
    profile: Profile


@dataclass(frozen=True)
class DemoCodes:
    employee: str = field(repr=False)
    specialist: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.employee or not self.specialist or self.employee == self.specialist:
            raise ValueError("Configure two distinct, nonempty demo access codes")

    def identify(self, code: str) -> Profile | None:
        candidate = code.encode()
        if compare_digest(candidate, self.employee.encode()):
            return Profile.EMPLOYEE
        if compare_digest(candidate, self.specialist.encode()):
            return Profile.SPECIALIST
        return None
