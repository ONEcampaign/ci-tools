def lint(path: str) -> int:
    """Lint one file.

    Args:
        path: The file to lint.

    Returns:
        The number of alerts.
    """
    # TODO: cache the rules.
    return 0


def fetch(pre_process: bool, path: str) -> list[str]:
    """Fetch the rows.

    Args:
        pre_process (bool): Whether to clean the data first.
        path: Where the file is saved.

    Returns:
        list[str]: The column names.
    """
    return []


def read(donor: str | list[str] | None = None) -> None:
    """Read one donor.

    Args:
        donor (str | list[str] | None): The donor code or codes to read.
    """
