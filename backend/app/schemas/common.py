from enum import Enum

ADVISORY_NOTICE = "Indicative decision aid only. Human review required."


class VerificationStatus(str, Enum):
    verified = "verified"
    not_verified = "not_verified"
