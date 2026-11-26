import hashlib
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)


class DocumentIdentity(Contract):
    source_id: Key
    document_key: Key

    @property
    def document_id(self) -> str:
        canonical = f"bankintel:document:v1:{self.source_id}:{self.document_key}"
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()


class DocumentVersionIdentity(Contract):
    document: DocumentIdentity
    version_key: Key

    @property
    def version_id(self) -> str:
        canonical = f"bankintel:version:v1:{self.document.document_id}:{self.version_key}"
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()
