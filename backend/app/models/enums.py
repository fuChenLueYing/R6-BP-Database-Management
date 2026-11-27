from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    ANALYST = "analyst"
    GUEST = "guest"


class ReviewStatus(StrEnum):
    STAGED = "staged"
    NEEDS_REVIEW = "needs_review"
    VERIFIED = "verified"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class IngestStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class PredictionStage(StrEnum):
    PRE_MATCH = "pre_match"
    POST_BAN = "post_ban"
    POST_LINEUP = "post_lineup"


class PredictionStatus(StrEnum):
    OK = "ok"
    LOW_CONFIDENCE = "low_confidence"
    FALLBACK = "fallback"
    REFUSE = "refuse"
    SUPERSEDED = "superseded_by_rule_change"


class ModelReleaseStage(StrEnum):
    CANDIDATE = "candidate"
    EVALUATED = "evaluated"
    SHADOW = "shadow"
    APPROVED = "approved"
    PRODUCTION = "production"
    ROLLED_BACK = "rolled_back"
    REJECTED = "rejected"


class FeedbackStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    REVIEWED = "reviewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class BPActionType(StrEnum):
    BAN_MAP = "BAN_MAP"
    PICK_MAP = "PICK_MAP"
    SELECT_SIDE = "SELECT_SIDE"
    SET_RESULT = "SET_RESULT"
    END_SERIES = "END_SERIES"


class CorrectionType(StrEnum):
    FACT = "fact"
    LABEL = "label"
    RULE = "rule"
    STYLE = "style"
    REWARD = "reward"


class DriftStatus(StrEnum):
    OBSERVING = "observing"
    CONFIRMED = "confirmed"
    RESOLVED = "resolved"
    REJECTED = "rejected"
