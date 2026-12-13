"""Scaffold, build and run the same customized consumer on native runners."""
import pytest

from .consumer import golang, python_cli, rust
from .lifecycle import prepare


@pytest.mark.parametrize(
    "language,adapter",
    [
        pytest.param("go", golang, id="go"),
        pytest.param("rust", rust, id="rust"),
        pytest.param("py", python_cli, id="python"),
    ],
)
def test_native_demo(tmp_path, language, adapter):
    prepare(tmp_path, language, adapter, "next", project_tests=False)
