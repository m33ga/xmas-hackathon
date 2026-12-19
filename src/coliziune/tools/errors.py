"""Errors the tools raise. The MCP server sends their message to the model as the tool error."""


class ProvisionNotFound(LookupError):
    """The provision is not in the corpus, or was not in force on the date asked."""
