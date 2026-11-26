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
    subject_id: str | None = None
    issuer: str | None = None
    groups: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FederatedIdentity:
    issuer: str
    subject: str
    email: str | None
    display_name: str | None
    groups: frozenset[str]


@dataclass(frozen=True)
class SessionIdentity:
    issuer: str
    subject: str
    profile: Profile
    groups: frozenset[str]


@dataclass(frozen=True)
class GroupRoleMapping:
    employee_groups: frozenset[str]
    specialist_groups: frozenset[str]

    def profile_for(self, groups: frozenset[str]) -> Profile | None:
        normalized = {group.casefold() for group in groups}
        if normalized & {group.casefold() for group in self.specialist_groups}:
            return Profile.SPECIALIST
        if normalized & {group.casefold() for group in self.employee_groups}:
            return Profile.EMPLOYEE
        return None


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
