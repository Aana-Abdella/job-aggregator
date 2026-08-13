"""Custom exception classes for the application."""


class JobAggregatorException(Exception):
    """Base exception for job aggregator application."""

    pass


class ConfigurationException(JobAggregatorException):
    """Raised when there's a configuration error."""

    pass


class RepositoryException(JobAggregatorException):
    """Raised when there's a repository operation error."""

    pass


class ValidationException(JobAggregatorException):
    """Raised when validation fails."""

    pass


class DataIntegrityException(JobAggregatorException):
    """Raised when data integrity is violated."""

    pass


class ExternalServiceException(JobAggregatorException):
    """Raised when external service operation fails."""

    pass


class TelegramBotException(JobAggregatorException):
    """Raised when Telegram bot operation fails."""

    pass


class AIServiceException(JobAggregatorException):
    """Raised when AI service operation fails."""

    pass
