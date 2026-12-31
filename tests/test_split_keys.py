import asyncio

import pytest

from autoregistry import (
    InvalidNameError,
    KeyCollisionError,
    Registry,
    RegistryDecorator,
)


def test_unsplit_async_handler():
    hosts = RegistryDecorator(split_keys=False)

    @hosts(name="Drive.Example.com", aliases=["cdn.example.com", "archive/v2"])
    async def download(tab, mod_dir):
        return tab, mod_dir

    assert hosts["drive.example.com"] is download
    assert hosts.get("DRIVE.EXAMPLE.COM") is download
    assert "CDN.example.com" in hosts
    assert hosts.get("missing", "archive/v2") is download
    assert asyncio.run(hosts["archive/v2"](tab=1, mod_dir=2)) == (1, 2)
    assert "archive.v2" not in hosts
    assert "drive" not in hosts


def test_unsplit_key_collisions():
    items = RegistryDecorator(split_keys=False)
    items["files.example"] = object()
    original = items["files.example"]
    with pytest.raises(KeyCollisionError):
        items["FILES.example"] = object()
    with pytest.raises(KeyCollisionError):
        items(name="unused", aliases="Files.example")(object())
    with pytest.raises(KeyCollisionError):
        items(name="unused", aliases=["a/b", "A/B"])(object())
    assert dict(items.items()) == {"files.example": original}


def test_case_sensitive_unsplit_keys():
    items = RegistryDecorator(split_keys=False, case_sensitive=True)
    items["A.B"] = 1
    items["a.b"] = 2
    assert items["A.B"] == 1
    assert items["a.b"] == 2
    assert "A/b" not in items


def test_unsplit_keys_preserve_recursive_registration():
    class Files(Registry, split_keys=False):
        pass

    class Local(Files, name="disk/v1"):
        pass

    class Text(Local, name="text.plain", aliases="text/plain"):
        pass

    assert Files["text.plain"] is Local["text/plain"] is Text
    assert Files["disk/v1"]["text.plain"] is Text
    assert "disk/v1.text.plain" not in Files


def test_each_parent_checks_its_own_key_format():
    class Paths(Registry):
        pass

    class Flat(Paths, split_keys=False):
        pass

    with pytest.raises(InvalidNameError):

        class Rejected(Flat, aliases="a.b"):
            pass

    assert not list(Flat)
    assert list(Paths) == ["flat"]


def test_unsplit_parent_accepts_child_with_hierarchical_keys():
    class Flat(Registry, split_keys=False, recursive=False):
        pass

    class Nested(Flat, name="api/v1", split_keys=True):
        pass

    class Resource(Nested):
        pass

    assert Flat["api/v1"]["resource"] is Resource
    assert "api/v1.resource" not in Flat


def test_root_still_validates_keys_without_a_parent_registry():
    with pytest.raises(InvalidNameError):

        class InvalidRoot(Registry, name="files.example"):
            pass

    with pytest.raises(KeyCollisionError):

        class DuplicateAliases(Registry, aliases=["a", "a"]):
            pass


def test_unsplit_keys_module_registration():
    import fake_module

    with pytest.raises(TypeError, match="split_keys"):
        RegistryDecorator(fake_module, split_keys=False)

    registry = RegistryDecorator(fake_module, split_keys=False, recursive=False)
    assert all(not isinstance(value, RegistryDecorator) for value in registry.values())
    assert len(registry) > 0
