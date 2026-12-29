import asyncio

import pytest

from autoregistry import (
    InvalidNameError,
    KeyCollisionError,
    Registry,
    RegistryDecorator,
)


def test_flat_async_handler():
    hosts = RegistryDecorator(flat_keys=True)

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


def test_flat_key_collisions():
    items = RegistryDecorator(flat_keys=True)
    items["files.example"] = object()
    original = items["files.example"]
    with pytest.raises(KeyCollisionError):
        items["FILES.example"] = object()
    with pytest.raises(KeyCollisionError):
        items(name="unused", aliases="Files.example")(object())
    with pytest.raises(KeyCollisionError):
        items(name="unused", aliases=["a/b", "A/B"])(object())
    assert dict(items.items()) == {"files.example": original}


def test_case_sensitive_flat_keys():
    items = RegistryDecorator(flat_keys=True, case_sensitive=True)
    items["A.B"] = 1
    items["a.b"] = 2
    assert items["A.B"] == 1
    assert items["a.b"] == 2
    assert "A/b" not in items


def test_flat_keys_preserve_recursive_registration():
    class Files(Registry, flat_keys=True):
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

    class Flat(Paths, flat_keys=True):
        pass

    with pytest.raises(InvalidNameError):

        class Rejected(Flat, aliases="a.b"):
            pass

    assert not list(Flat)
    assert list(Paths) == ["flat"]


def test_flat_parent_accepts_child_with_hierarchical_keys():
    class Flat(Registry, flat_keys=True, recursive=False):
        pass

    class Nested(Flat, name="api/v1", flat_keys=False):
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


def test_flat_keys_module_registration():
    import fake_module

    with pytest.raises(TypeError, match="flat_keys"):
        RegistryDecorator(fake_module, flat_keys=True)

    registry = RegistryDecorator(fake_module, flat_keys=True, recursive=False)
    assert all(not isinstance(value, RegistryDecorator) for value in registry.values())
    assert len(registry) > 0
