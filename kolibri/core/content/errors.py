from rest_framework.exceptions import APIException
from rest_framework.status import HTTP_503_SERVICE_UNAVAILABLE

from kolibri.core.errors import KolibriError


class InvalidStorageFilenameError(KolibriError):
    pass


class InsufficientStorageSpaceError(KolibriError):
    pass


class SchemaNotFoundError(KolibriError):
    pass


class SearchUnavailableError(APIException):
    """
    Base class for what a search adapter raises when it has a level for a search
    but cannot answer it. Reaches the client for a ``question`` only: a
    ``search`` falls back to the keyword search.
    """

    status_code = HTTP_503_SERVICE_UNAVAILABLE


class SearchBusyError(SearchUnavailableError):
    default_detail = "The search model is busy."
    default_code = "search_busy"


class SearchFailedError(SearchUnavailableError):
    default_detail = "The search model failed."
    default_code = "search_failed"
