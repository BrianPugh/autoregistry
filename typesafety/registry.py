"""Static type-safety assertions for ``Registry``.

These are checked by pyright, not executed at runtime. ``assert_type`` verifies
an expression's inferred type, and a ``# pyright: ignore`` comment asserts that
a static type error *is* expected on that line. This directory enables
``reportUnnecessaryTypeIgnoreComment`` (see ``[tool.pyright]`` in
``pyproject.toml``), so a negative assertion fails if its expected error ever
disappears.

A bare ``# pyright: ignore`` (no rule code) is used intentionally: the rule name
for that diagnostic varies across pyright versions.

``assert_type`` is imported from ``typing`` (3.11+) rather than
``typing_extensions``: this module is only ever analyzed by pyright (pytest does
not collect it), so the import is never executed and needs no runtime backport.
"""

from typing import Any, Iterable, Optional, Union, assert_type, cast

from autoregistry import Registry, RegistryDecorator


class Foo(Registry):
    pass


def test_subclass_instances_keep_their_type() -> None:
    # Instantiating a Registry subclass yields that subclass, not the internal
    # decorator type. This is the core guarantee of the typed public API.
    assert_type(Foo(), Foo)


def test_bare_registry_is_registry() -> None:
    assert_type(Registry(), Registry)


def test_unregister() -> None:
    registry = RegistryDecorator()
    assert_type(registry.unregister("name"), None)
    assert_type(Foo.unregister(name="bar"), None)
    registry.unregister(1)  # pyright: ignore
    Foo.unregister(1)  # pyright: ignore


def test_class_mode_lookup_returns_subclass_type() -> None:
    # Class-mode lookups report the registry's own type (registered values are
    # subclasses), so the result is callable and yields an instance.
    assert_type(Foo["bar"], type[Foo])
    assert_type(Foo["bar"](), Foo)


def test_class_mode_get_mirrors_getitem() -> None:
    # ``get`` follows the same self-type rule as ``__getitem__``: registered
    # values are subclasses of the registry class.
    assert_type(Foo.get("bar"), Optional[type[Foo]])
    assert_type(Foo.get("bar", 5), Union[type[Foo], int])
    # A string default names a fallback key. Either lookup returns a class.
    assert_type(Foo.get("bar", "fallback"), type[Foo])


def test_decorator_interface_via_cast() -> None:
    registry = cast(RegistryDecorator, Registry())

    @registry
    def handler() -> None:
        ...

    # Registered lookups are intentionally ``Any``: a registry may hold
    # arbitrary classes or functions.
    assert_type(registry["handler"], Any)


def test_decorator_preserves_signature() -> None:
    # ``RegistryDecorator`` is the fully-typed spelling of the decorator
    # interface (``Registry()`` constructs one at runtime, but is statically
    # typed as ``Registry``; see ``Registry.__new__``).
    registry = RegistryDecorator()

    @registry
    def handler(target: str) -> float:
        return 1.0

    # Decorating returns the object unchanged: the signature must survive.
    assert_type(handler("x"), float)
    handler(None)  # pyright: ignore

    @registry(name="renamed", aliases="alias")
    def other(count: int) -> str:
        return str(count)

    assert_type(other(1), str)


def test_decorator_registers_class_unchanged() -> None:
    registry = RegistryDecorator()

    @registry
    class Widget:
        pass

    assert_type(Widget(), Widget)


def test_decorator_subclass_can_extend_call() -> None:
    # Subclassing ``RegistryDecorator`` with a widened ``__call__`` (extra
    # keyword-only options, like a caching registry) must remain legal
    # alongside the base-class overloads, and decorating must still work.
    class CachedRegistry(RegistryDecorator):
        def __call__(
            self,
            obj: Any = None,
            /,
            *,
            name: str = "",
            aliases: Union[str, None, Iterable[str]] = None,
            maxsize: Optional[int] = None,
        ) -> Any:
            return super().__call__(obj, name=name, aliases=aliases)

    cached = CachedRegistry()

    @cached
    def compute(x: int) -> int:
        return x


def test_keys_must_be_strings() -> None:
    # Indexing with a non-str key is a static type error.
    Foo[None]  # pyright: ignore


async def test_unsplit_keys_preserve_async_signature() -> None:
    handlers = RegistryDecorator(split_keys=False)

    @handlers(name="files.example.org")
    async def download(path: str) -> int:
        return len(path)

    assert_type(await download(path="file"), int)
    await download(other="file")  # pyright: ignore


def test_class_key_attribute_preserves_lookup_type() -> None:
    class Document(Registry, key_attribute="kind"):
        pass

    class Text(Document):
        kind = "plain"

    assert_type(Document["plain"], type[Document])
    assert_type(Document.get("plain"), Optional[type[Document]])
