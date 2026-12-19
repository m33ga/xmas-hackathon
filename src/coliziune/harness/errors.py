"""Errors a review can end with, each with a message a person can act on."""


class NotReviewable(ValueError):
    """The change set has no operations to review."""


class ServiceUnavailable(RuntimeError):
    """A service the review needs could not be reached."""


class ModelUnavailable(ServiceUnavailable):
    """The model server did not answer."""


class ToolServerUnavailable(ServiceUnavailable):
    """The MCP tool server could not be reached."""


class ReviewFailed(RuntimeError):
    """The model did not produce a review within the limits of the procedure."""
