import re

import pytest

import autoregistry
from autoregistry._registry import _Registry
from autoregistry.config import RegistryConfig
from autoregistry.regex import key_split, to_snake_case


def test_to_snake():
    assert to_snake_case("FooBar") == "foo_bar"
    assert to_snake_case("foo_bar") == "foo_bar"
    assert to_snake_case("FOOBar") == "foo_bar"
    assert to_snake_case("fooBar") == "foo_bar"
    assert to_snake_case("fooBAR") == "foo_bar"
    assert to_snake_case("FOOBAR") == "foobar"
    assert to_snake_case("Foo_Bar") == "foo_bar"


def test_registry_config_update():
    config = RegistryConfig()
    config.update(
        {
            "suffix": "test",
        }
    )

    assert config.suffix == "test"


def test_registry_config_update_invalid_key():
    config = RegistryConfig()
    with pytest.raises(TypeError):
        config.update({"suffix": "test", "not_valid_config_key": None})
    assert config.suffix == ""


def test_registry_config_update_rejects_non_fields():
    config = RegistryConfig()
    with pytest.raises(TypeError):
        config.update({"copy": None})
    assert config.copy() == config


def test_registry_config_update_regex():
    config = RegistryConfig(regex="^A")
    config.update({"regex": "^B"})
    assert config.format("Beta") == "beta"
    with pytest.raises(autoregistry.InvalidNameError):
        config.format("Alpha")

    config.update({"regex": ""})
    assert config.format("Alpha") == "alpha"


def test_registry_config_update_invalid_regex():
    config = RegistryConfig(regex="^A")
    with pytest.raises(re.error):
        config.update({"regex": "["})
    assert config.regex == "^A"
    with pytest.raises(autoregistry.InvalidNameError):
        config.format("Beta")


def test_registry_config_cannot_derive_name():
    __registry__ = _Registry(RegistryConfig())
    foo = "foo"
    with pytest.raises(autoregistry.CannotDeriveNameError):
        __registry__.register(foo)


def test_key_split():
    assert key_split("foo") == [
        "foo",
    ]
    assert key_split("foo.") == ["foo", ""]
    assert key_split("foo/") == ["foo", ""]
    assert key_split("foo.bar") == ["foo", "bar"]
    assert key_split("foo.bar.") == ["foo", "bar", ""]
    assert key_split("foo/bar") == ["foo", "bar"]
    assert key_split("foo.bar/baz") == ["foo", "bar", "baz"]
