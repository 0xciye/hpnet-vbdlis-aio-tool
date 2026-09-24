"""Excel to DOCX registration form builder.

The package is intentionally split from the legacy VBDLIS workbook writer.  It
shares the launcher theme and the existing Word OOXML renderer, but keeps an
immutable source snapshot so changing sheets or workbooks cannot retain stale
worksheet references.
"""

from .core.service import RegistrationService

__all__ = ["RegistrationService"]
