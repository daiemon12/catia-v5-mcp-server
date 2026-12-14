"""Typed tool failures that keep a stable machine-readable code.

Tools raise these when they can classify a failure better than the generic
COM_ERROR the server assigns to arbitrary exceptions. ``modified`` states
whether the model may have changed before the failure: False when the
failure was detected before any CATIA call that could change it, None when
unknown (the default, so a raise after a mutation never claims the model is
untouched).
"""

from __future__ import annotations


class CATIAToolError(Exception):
    code = "COM_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        modified: bool | None = None,
    ) -> None:
        super().__init__(message)
        if code:
            self.code = code
        self.modified = modified


class NoActiveDocument(CATIAToolError):
    code = "NO_ACTIVE_DOCUMENT"


class WrongDocumentType(CATIAToolError):
    code = "WRONG_DOCUMENT_TYPE"


class UnsupportedCapability(CATIAToolError):
    code = "UNSUPPORTED_CAPABILITY"
