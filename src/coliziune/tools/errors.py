"""Errors the tools raise. The MCP server sends their message to the model as the tool error."""


class ProvisionNotFound(LookupError):
    """The provision is not in the corpus, or was not in force on the date asked."""


class ChangeSetNotFound(LookupError):
    """No change set with this id (and revision) is stored."""


class SearchUnavailable(RuntimeError):
    """A search cannot run now, for example because the embedding server is down."""
