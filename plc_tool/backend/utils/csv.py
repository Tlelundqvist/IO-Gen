import csv


def detect_csv_delimiter(text: str, default: str = ";") -> str:
    sample = "\n".join(text.splitlines()[:5]).strip()
    if not sample:
        return default
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        return dialect.delimiter
    except csv.Error:
        return default


def csv_escape(value: str | None, delimiter: str = ";") -> str:
    if not value:
        return ""
    if any(char in value for char in [delimiter, '"', "\n", "\r"]):
        return '"' + value.replace('"', '""') + '"'
    return value
