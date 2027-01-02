"""Negative controls and evidence attribution for business isolation."""

import pytest

from acceptance import business
from scripts import family_health as health


def snapshot(*units):
    layers = {"entry": {"main"}, "command": {"commands"}, "infrastructure": {"config"},
              "business": set(units)}
    graph = {name: set() for name in set.union(*layers.values())}
    return graph, layers, {name: set() for name in graph}


@pytest.mark.parametrize("language", ["go", "rust", "python"])
def test_direct_peer_edge_is_not_hidden_by_the_business_source_set(language):
    first, second = ("app.logic.sales", "app.logic.tax") if language == "python" else ("sales", "tax")
    data = graph, _, imports = snapshot(first, second)
    graph[first].add("config")
    allowed = {"os"}.__contains__
    imports[second].add("os")
    assert business.forbidden(language, data, allowed) is None
    graph[first].add(second)
    assert business.forbidden(language, data, allowed) == (first, second)
    graph[first].clear()
    imports[second].add("vendor")
    assert business.forbidden(language, data, allowed) == (second, "vendor")


def test_python_initialization_and_local_submodules_are_not_other_features():
    origin = "app.logic.sales.items"
    data = graph, _, _ = snapshot("app.logic", "app.logic.sales", origin, "app.logic.sales.rules")
    graph["app.logic"].add("app")
    graph[origin].update({"app.logic.sales", "app.logic.sales.rules"})
    assert business.forbidden("python", data, set().__contains__) is None
    graph["app.logic"].add("app.logic.sales")
    assert business.forbidden("python", data, set().__contains__) == ("app.logic", "app.logic.sales")


def test_graph_must_cover_all_business_units():
    data = _, _, imports = snapshot("sales")
    del imports["sales"]
    with pytest.raises(ValueError, match="Incomplete"):
        business.forbidden("go", data, set().__contains__)


def test_undetected_control_restores_source_without_accusing_the_implementation(tmp_path):
    path = tmp_path / "lib.rs"
    path.write_text("original")
    controls = {
        "peer": (path, "peer", "sales", "tax"),
        "external": (path, "external", "sales", "vendor"),
    }
    read = lambda: snapshot("sales", "tax")
    with pytest.raises(ValueError, match="Missed"):
        business.challenge("rust", read, set().__contains__, controls)
    assert path.read_text() == "original"
    del controls["peer"]
    with pytest.raises(ValueError, match="Both"):
        business.challenge("rust", read, set().__contains__, controls)


def test_native_check_must_accept_restored_project(tmp_path):
    path = tmp_path / "probe"
    controls = {"peer": (path, "peer", "a", "b"), "external": (path, "external", "a", "vendor")}
    observed = []

    def read():
        data = graph, _, imports = snapshot("a", "b")
        if path.exists():
            if path.read_text() == "peer":
                graph["a"].add("b")
            else:
                imports["a"].add("vendor")
        return data

    def native(file, target):
        assert path.exists() == (file is not None)
        if observed and file is None:
            raise ValueError("stale diagnostic after restoration")
        observed.append(target)

    with pytest.raises(ValueError, match="stale diagnostic"):
        business.challenge("go", read, set().__contains__, controls, native)
    assert observed == [None, "b", "vendor"]


def test_native_miss_is_inconclusive(tmp_path):
    path = tmp_path / "probe"
    controls = {"peer": (path, "peer", "a", "b"), "external": (path, "external", "a", "vendor")}

    def read():
        data = graph, _, _ = snapshot("a", "b")
        if path.exists():
            graph["a"].add("b")
        return data

    def native(file, target):
        if file:
            raise ValueError("missed native control")

    with pytest.raises(ValueError, match="native"):
        business.challenge("go", read, set().__contains__, controls, native)
    assert not path.exists()


def test_only_original_dependency_can_record_a_violation(tmp_path, monkeypatch):
    receipt = tmp_path / "receipt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(business, "unpack", lambda *args: tmp_path)

    def incomplete(source):
        raise ValueError("missing control")

    monkeypatch.setattr(business, "go", incomplete)
    with pytest.raises(ValueError, match="missing control"):
        business.check("go", tmp_path)
    assert not receipt.exists()
    monkeypatch.setattr(business, "go", lambda source: ("sales", "tax"))
    with pytest.raises(SystemExit, match="sales -> tax"):
        business.check("go", tmp_path)
    assert receipt.read_text() == "arch004=failed\n"


@pytest.mark.parametrize("lang", ["go", "rust", "py"])
def test_current_attempt_earns_at_most_partial_evidence(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ARCH-004", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check business dependencies", "conclusion": "success"}
    marker = {"name": "Record ARCH-004 violation", "conclusion": "skipped"}
    partial = {"name": "Record ARCH-004 partial evidence", "conclusion": "success"}
    skipped = dict(partial, conclusion="skipped")
    broken, found = dict(check, conclusion="failure"), dict(marker, conclusion="success")
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker, partial])
    for steps, conclusion, expected in [
        ([check, marker, partial], "success", "partial"),
        ([check, marker], "success", "unverified"),
        ([check, marker, partial, partial], "success", "unverified"),
        ([check, marker, skipped], "success", "unverified"),
        ([check, found, partial], "success", "unverified"),
        ([broken, marker, skipped], "failure", "unverified"),
        ([broken, found, partial], "failure", "unverified"),
        ([broken, found, skipped], "failure", "failed"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        result = health.outcome([prior, current], name, 71, 2)
        assert result["features"] == expected
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-ARCH-004"]
        assert row["status"] == expected
        if expected == "partial":
            assert "design review" in row["reason"]
            assert row["url"].endswith("/job/29")


def test_temporary_domain_is_registered_then_removed(tmp_path):
    import tomllib

    cargo = tmp_path / "Cargo.toml"
    original = '[workspace]\nmembers = ["crates/domain"]\n'
    cargo.write_text(original)
    config = tmp_path / "ckeletin-project.toml"
    config.write_text('[layers]\ndomain = ["crates/domain"]\n')
    with pytest.raises(RuntimeError, match="abort"):
        with business.second_domain(tmp_path):
            members = tomllib.loads(cargo.read_text())["workspace"]["members"]
            assert members == ["crates/domain", "crates/archpeer"]
            raise RuntimeError("abort")
    assert cargo.read_text() == original
    assert config.read_text() == '[layers]\ndomain = ["crates/domain"]\n'
    assert not (tmp_path / "crates/archpeer").exists()
