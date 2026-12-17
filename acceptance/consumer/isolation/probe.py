"""Run inside the generated environment without importing the command dispatcher."""
from app.logic.customers import execute
from app.logic.greeting import greet

if greet("hello") != "hello" or execute("add", "456") != {"valid": True}:
    raise ValueError("Unexpected greeting or add result")
if execute("list", None) != {"customers": ["456"]}:
    raise ValueError("Unexpected list result")
try:
    execute("validate", "bad")
except ValueError as exc:
    if str(exc) != "expected a numeric ID":
        raise
else:
    raise ValueError("Invalid identifier was accepted")
