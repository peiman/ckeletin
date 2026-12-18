"""Native report generators and their declaration sources."""

import sys

COMMANDS = {
    "go": ("task", "generate:conformance-report"),
    "rust": ("just", "conform-report"),
    "python": (sys.executable, "-m", "framework.conform", "--write"),
}
FILES = {"go": "conformance-mapping.yaml", "rust": "conformance-mapping.toml", "python": "framework/mapping.py"}
