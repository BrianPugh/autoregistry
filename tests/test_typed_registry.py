"""Behavior shared by typed registry lookups and decorators."""

from types import ModuleType
from typing import Optional, Protocol, get_type_hints

import pytest

from autoregistry import KeyCollisionError, RegistryView, TypedRegistry


class Handler(Protocol):
    def __call__(self, path: str) -> int:
        ...


def test_decorators_keep_the_original_callable():
    handlers = TypedRegistry[Handler](suffix="_handler")

    @handlers
    def count_handler(path: str) -> int:
        return len(path)

    @handlers()
    def size_handler(path: str) -> int:
        return len(path.encode())

    @handlers(name="Read", aliases="Load")
    def read(path: str) -> int:
        return len(path)

    assert handlers["COUNT"] is count_handler
    assert handlers["size"] is size_handler
    assert handlers["read"] is handlers["LOAD"] is read
    assert handlers["read"](path="file") == 4


def test_direct_registration_preserves_extra_parameters():
    handlers = TypedRegistry[Handler]()

    def read(path: str, *, extra: int = 0) -> int:
        return len(path) + extra

    handlers["read"] = read
    assert handlers["read"] is read
    assert read("file", extra=2) == 6


def test_aliases_and_collisions():
    numbers = TypedRegistry[int]()
    assert numbers(1, name="One", aliases=iter(["First", "Start"])) == 1
    assert numbers["one"] == numbers["first"] == numbers["start"] == 1
    with pytest.raises(KeyCollisionError):
        numbers(2, name="two", aliases=["second", "FIRST"])
    with pytest.raises(KeyCollisionError):
        numbers["ONE"] = 2
    assert list(numbers) == ["one", "first", "start"]


def test_case_sensitive_assignment_and_overwrite():
    values = TypedRegistry[int](case_sensitive=True, overwrite=True)
    values["a"] = 1
    values["A"] = 2
    values["a"] = 3
    assert dict(values.items()) == {"a": 3, "A": 2}
    assert list(values.keys()) == ["a", "A"]
    assert list(values.values()) == [3, 2]
    assert len(values) == 2
    values.clear()
    assert not values


def test_get_treats_a_string_default_as_a_fallback_key():
    values = TypedRegistry[int]()
    values["first"] = 1
    assert values.get("first", "missing") == 1
    assert values.get("missing") is None
    assert values.get("missing", 42) == 42
    assert values.get("missing", "FIRST") == 1
    with pytest.raises(KeyError):
        values.get("missing", "unknown")


def test_lookups_do_not_traverse_stored_values():
    configs = TypedRegistry[dict]()
    configs["server"] = {"port": 8080}
    assert configs["server"] == {"port": 8080}
    for key in ("server.port", "server/port"):
        assert key not in configs
        assert configs.get(key) is None
        with pytest.raises(KeyError):
            configs[key]


def test_module_is_a_single_value():
    modules = TypedRegistry[ModuleType]()
    module = ModuleType("example")
    vars(module)["attr"] = 42
    assert modules(module) is module
    assert list(modules) == ["example"]
    assert modules["example"] is module


def test_explicit_none_is_a_value():
    values = TypedRegistry[Optional[int]]()
    assert values(None, name="empty") is None
    values["other"] = None
    assert "empty" in values and "other" in values
    assert values.get("empty", 10) is None
    assert values["other"] is None


def test_registration_does_not_compare_values():
    class Entry:
        def __eq__(self, other):
            raise AssertionError(
                "Values should never be compared to the registry class"
            )

    entries = TypedRegistry[Entry]()
    item = Entry()
    entries["one"] = item
    assert entries["one"] is item


def test_public_annotations_are_resolvable():
    assert "config" in get_type_hints(TypedRegistry.__init__)
    for interface in (TypedRegistry, RegistryView):
        for name in ("keys", "items", "values"):
            assert "return" in get_type_hints(getattr(interface, name))


def test_literal_keys_and_aliases():
    values = TypedRegistry[int]()
    view: RegistryView[int] = values
    values(1, name="Example.COM", aliases="Site/File")
    values["Example/COM"] = 2
    assert view["example.com"] == view.get("SITE/file") == 1
    assert "EXAMPLE/com" in view
    assert view["example/com"] == 2
    with pytest.raises(KeyCollisionError):
        values(3, name="new", aliases=["other", "site/file"])
    assert list(view) == ["example.com", "site/file", "example/com"]


@pytest.mark.parametrize(
    "options",
    [
        {"split_keys": True},
        {"split_keys": False},
        {"recursive": False},
        {"register_self": True},
        {"redirect": False},
        {"key_attribute": "id"},
    ],
)
def test_rejects_options_for_other_registry_types(options):
    with pytest.raises(TypeError):
        TypedRegistry[int](**options)
