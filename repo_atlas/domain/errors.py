"""Domain-level exceptions that routes can translate without ORM details."""

from __future__ import annotations


class DomainError(Exception):
    """Base error with a stable code."""

    code = "domain_error"


class NotFound(DomainError):
    code = "not_found"


class RevisionConflict(DomainError):
    code = "revision_conflict"


class TaskConflict(DomainError):
    code = "task_conflict"


class ValidationFailure(DomainError):
    code = "validation_error"


class ModelFailure(DomainError):
    """The model endpoint failed before a usable structured answer existed."""

    code = "model_failure"


class ConfigChanged(TaskConflict):
    """The task was confirmed against a different BYOK destination."""

    code = "config_changed"


class BudgetExceeded(TaskConflict):
    code = "budget_exceeded"


class DeadlineExceeded(TaskConflict):
    code = "deadline_exceeded"

