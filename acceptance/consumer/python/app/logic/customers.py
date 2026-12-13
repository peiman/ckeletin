"""Business logic shared by the demo's customer and invoice commands."""

from pathlib import Path


def execute(action, identifier):
    records = Path("customers.txt")
    if action == "list":
        return {"customers": records.read_text().splitlines()}
    if not identifier.isascii() or not identifier.isdigit():
        raise ValueError("expected a numeric ID")
    if action == "add":
        with records.open("a") as out:
            out.write(identifier + "\n")
    return {"valid": True}
