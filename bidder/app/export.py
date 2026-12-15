"""Excel export of the Data page: every imported row, with the columns, labels and order of fields.yml."""
import io

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DURATION_FORMAT = "[h]:mm"          # durations are stored in minutes: an Excel time is a fraction of a day
MINUTES_PER_DAY = 1440


def _text_cell(ws, value):
    """A text cell. Text is never a formula, even when it starts with '='."""
    cell = WriteOnlyCell(ws, value=value)
    cell.data_type = "s"
    return cell


def build_xlsx(columns, rows):
    """Bytes of an .xlsx file. columns: [{field, label, kind}]; rows: dicts keyed by field."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Data")
    ws.freeze_panes = "A2"
    for i, col in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(10, min(40, len(col["label"]) + 4))
    bold = Font(bold=True)
    head = []
    for col in columns:
        cell = _text_cell(ws, col["label"])
        cell.font = bold
        head.append(cell)
    ws.append(head)
    for row in rows:
        line = []
        for col in columns:
            value, kind = row.get(col["field"]), col["kind"]
            if value is None or value == "":
                line.append(None)
            elif kind == "duration":
                cell = WriteOnlyCell(ws, value=value / MINUTES_PER_DAY)
                cell.number_format = DURATION_FORMAT
                line.append(cell)
            elif kind in ("int", "bool", "decimal"):
                line.append(value)
            else:
                line.append(_text_cell(ws, str(value)))
        ws.append(line)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
