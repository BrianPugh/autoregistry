"""Pyright checks for homogeneous registries and read-only class aliases."""

from typing import Any, Optional, Protocol, Union, assert_type

from autoregistry import Registry, RegistryDecorator, RegistryView, TypedRegistry
from autoregistry.config import EntryOptions


class Handler(Protocol):
    async def __call__(self, path: str) -> int: ...


async def test_handler_registry() -> None:
    handlers = TypedRegistry[Handler]()

    @handlers
    async def upload(path: str) -> int:
        return len(path)

    @handlers(name="read", aliases="download")
    async def download(path: str) -> int:
        return len(path)

    handlers["copy"] = download
    assert_type(handlers["read"], Handler)
    assert_type(handlers.get("read"), Optional[Handler])
    assert_type(handlers.get("read", None), Optional[Handler])
    assert_type(handlers.get("read", "upload"), Handler)
    assert_type(handlers.get("read", 0), Union[Handler, int])
    assert_type(next(iter(handlers.keys())), str)
    assert_type(next(iter(handlers.values())), Handler)
    assert_type(next(handlers.items()), tuple[str, Handler])
    assert_type(await handlers["copy"](path="file"), int)
    assert_type(await upload(path="file"), int)
    await handlers["read"](other="file")  # pyright: ignore
    await handlers.get("missing")(path="file")  # pyright: ignore
    handlers["bad"] = 42  # pyright: ignore
    handlers[0] = upload  # pyright: ignore
    test_read_only_interface(handlers)

    @handlers(name="bad")  # pyright: ignore
    async def renamed(other: str) -> int:
        return 0

    @handlers  # pyright: ignore
    def sync(path: str) -> int:
        return 0

    @handlers  # pyright: ignore
    async def extra_required(path: str, limit: int) -> int:
        return limit

    @handlers(name="wrong-return")  # pyright: ignore
    async def wrong_return(path: str) -> str:
        return path

    async def extended(path: str, *, limit: int = 1) -> int:
        return limit

    handlers["extended"] = extended
    assert_type(await extended(path="file", limit=2), int)


def test_read_only_interface(handlers: RegistryView[Handler]) -> None:
    assert_type(handlers["read"], Handler)
    assert_type(handlers.get("x", None), Optional[Handler])
    assert_type(handlers.get("x", "y"), Handler)
    assert_type(next(iter(handlers.values())), Handler)
    _wider: RegistryView[object] = handlers
    handlers.clear()  # pyright: ignore
    handlers["copy"] = handlers["read"]  # pyright: ignore


def test_class_alias() -> None:
    class Reader(Registry):
        pass

    readers: RegistryView[type[Reader]] = Reader
    assert_type(readers["text"], type[Reader])
    assert_type(readers.get("text"), Optional[type[Reader]])
    assert_type(readers.get("text", "plain"), type[Reader])
    assert_type(readers.get("text", None), Optional[type[Reader]])


def test_untyped_registry_still_allows_mixed_entries() -> None:
    registry = RegistryDecorator()
    assert_type(registry["any"], Any)
    assert_type(registry.get("any"), Any)
    assert_type(registry.get("any", 42), Any)


def test_optional_entry() -> None:
    counts = TypedRegistry[Optional[int]]()
    counts(None, name="empty")
    assert_type(counts["empty"], Optional[int])
    assert_type(counts.get("missing", "empty"), Optional[int])
    counts["wrong"] = "0"  # pyright: ignore


def test_entry_options() -> None:
    options: EntryOptions = {"case_sensitive": True, "transform": str.lower}
    TypedRegistry[int](**options)
    TypedRegistry[int](transform=lambda name: name.upper(), overwrite=True)
    TypedRegistry[int](split_keys=False)  # pyright: ignore
    TypedRegistry[int](recursive=True)  # pyright: ignore
    TypedRegistry[int](key_attribute="id")  # pyright: ignore
    TypedRegistry[int](prefix=1)  # pyright: ignore
    TypedRegistry[int](transform=len)  # pyright: ignore
