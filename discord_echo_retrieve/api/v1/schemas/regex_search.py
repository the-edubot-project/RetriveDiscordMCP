from typing import Literal
from pydantic import Field

from .common import DateRangeRequest


class RegexSearchRequest(DateRangeRequest):
    key_word: str = Field(..., description="Palabra clave a buscar en los mensajes crudos de Discord.")
    type_search: Literal["ilike", "regex"] = Field(
        ...,
        description="ilike: subcadena (p. ej. 'python' encuentra 'python3'). regex: palabra exacta.",
    )
