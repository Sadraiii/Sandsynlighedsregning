"""Method templates, one module per problem type. Add a module and list it in ``ALL``."""
from __future__ import annotations

from ..model import MethodTemplate
from . import conditional_multiplication

ALL: tuple[MethodTemplate, ...] = (
    conditional_multiplication.TEMPLATE,
)

BY_ID: dict[str, MethodTemplate] = {t.id: t for t in ALL}
