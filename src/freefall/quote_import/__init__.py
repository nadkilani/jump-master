"""Read supplier CSV and Excel files into canonical quote CSV with a saved column mapping.

Quote import contract v1, offline and standard library only. The mapping profile
comes from the mapping page (#302); the canonical CSV goes to the quote
comparison engine (#299). See README.md in this folder.

    from freefall.quote_import import import_quotes, write_outputs
    conversion = import_quotes("profile.json", "supplier.xlsx", sheet="Quotes")
    write_outputs(conversion, "quotes.csv", "quotes.provenance.json")
"""

from .contract import CANONICAL, Profile, QuoteImportError, load_profile, parse_profile
from .convert import Conversion, QuoteRow, check_outputs, convert, import_quotes, write_outputs
from .sources import Cell, Row, Table, read_csv_bytes, read_source, read_xlsx_bytes

__all__ = [
    "CANONICAL",
    "Cell",
    "Conversion",
    "Profile",
    "QuoteImportError",
    "QuoteRow",
    "Row",
    "Table",
    "check_outputs",
    "convert",
    "import_quotes",
    "load_profile",
    "parse_profile",
    "read_csv_bytes",
    "read_source",
    "read_xlsx_bytes",
    "write_outputs",
]
