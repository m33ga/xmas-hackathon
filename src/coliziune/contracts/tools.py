"""MCP tool outputs (contract 5). Every result carries version ids (`{provision_id}@{valid_from}`)."""

from datetime import date

from pydantic import Field

from coliziune.contracts.acts import ActId
from coliziune.contracts.base import ContractModel
from coliziune.contracts.ids import ProvisionIdStr, VersionIdStr, version_id

DEFAULT_MAX_CHARS = 2000


class ProvisionVersion(ContractModel):
    """One row of `provision_version` (contract 2): the text of a provision valid from a date."""

    provision_id: ProvisionIdStr
    valid_from: date
    valid_to: date | None = None
    text: str = Field(description="Empty when repealed")
    amended_by: ActId | None = None
    content_hash: str

    @property
    def version_id(self) -> str:
        return version_id(self.provision_id, self.valid_from)


class ActSummary(ContractModel):
    """`list_acts`: one entry of the corpus map."""

    id: ActId
    kind: str = Field(description="'code' | 'law' | 'decision' | 'constitution' | ...")
    title: str
    in_force_on: date | None = None
    provisions: int = Field(ge=0, description="Number of provisions in the corpus")


class ProvisionView(ContractModel):
    """`get_provision`: one provision as of a date, with its child ids."""

    id: ProvisionIdStr
    version: VersionIdStr
    act: ActId
    heading: str | None = None
    text: str
    valid_from: date
    valid_to: date | None = None
    amended_by: ActId | None = None
    children: list[ProvisionIdStr] = Field(default_factory=list)
    truncated: bool = False


class ArticleView(ContractModel):
    """`get_article`: like `ProvisionView`, with `children` expanded recursively."""

    id: ProvisionIdStr
    version: VersionIdStr
    act: ActId
    heading: str | None = None
    text: str
    valid_from: date
    valid_to: date | None = None
    amended_by: ActId | None = None
    children: list["ArticleView"] = Field(default_factory=list)
    truncated: bool = False


class CitingHit(ContractModel):
    """`who_cites`: a provision version that cites the given id."""

    from_id: ProvisionIdStr
    version: VersionIdStr
    citation: str = Field(description="The citation as written, e.g. 'art.16 alin.(2)'")
    snippet: str


class SearchHit(ContractModel):
    """`search_text` and `search_semantic`."""

    id: ProvisionIdStr
    version: VersionIdStr
    heading: str | None = None
    snippet: str
    score: float


class DefinitionHit(ContractModel):
    """`get_definitions`: a definition provision that matches the term."""

    id: ProvisionIdStr
    version: VersionIdStr
    snippet: str


class HistoryEntry(ContractModel):
    """`get_history`: one version of a provision."""

    version: VersionIdStr
    valid_from: date
    valid_to: date | None = None
    amended_by: ActId | None = None
    text: str
    truncated: bool = False


class ApplyResult(ContractModel):
    """`apply_change_set`: one target before and after applying the ops. None when the unit does not exist."""

    before: str | None
    after: str | None
    truncated: bool = False
