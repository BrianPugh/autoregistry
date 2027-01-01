"""Homogeneous registries and a read-only interface for registry consumers."""

from functools import partial
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Generator,
    Generic,
    Iterable,
    KeysView,
    Optional,
    Protocol,
    Tuple,
    TypeVar,
    Union,
    ValuesView,
    overload,
)

from ._registry import _DictMixin, _Registry
from .config import EntryOptions, RegistryConfig, _Unpack

_T = TypeVar("_T")
_T_co = TypeVar("_T_co", covariant=True)
_D = TypeVar("_D")
_MISSING = object()


class RegistryView(Protocol[_T_co]):
    """Read-only interface for querying a registry through a typed alias."""

    def __getitem__(self, key: str) -> _T_co:
        ...

    @overload
    def get(self, key: str) -> Optional[_T_co]:
        ...

    @overload
    def get(self, key: str, default: str) -> _T_co:
        ...

    @overload
    def get(self, key: str, default: _D) -> Union[_T_co, _D]:
        ...

    def keys(self) -> KeysView[str]:
        ...

    def values(self) -> ValuesView[_T_co]:
        ...

    def items(self) -> Generator[Tuple[str, _T_co], None, None]:
        ...

    def __iter__(self) -> Generator[str, None, None]:
        ...

    def __len__(self) -> int:
        ...

    def __contains__(self, key: str) -> bool:
        ...


class TypedRegistry(_DictMixin, Generic[_T]):
    """Register values of a single declared type under individual keys.

    Lookups only return registered values. Modules are entries in their own
    right, and a lookup never descends into a value. Use RegistryDecorator
    for module discovery or hierarchical lookups.
    """

    def __init__(self, **config: _Unpack[EntryOptions]) -> None:
        """Always treat the entire name, including dots and slashes, as one key."""
        for key in config:
            if key not in EntryOptions.__annotations__:
                raise TypeError(f"Unexpected TypedRegistry option {key!r}")
        self.__registry__ = _Registry(RegistryConfig(split_keys=False, **config))

    def __setitem__(self, key: str, value: _T) -> None:
        self.__registry__.register(value, name=key)

    @overload
    def __call__(
        self,
        obj: _T,
        /,
        *,
        name: str = "",
        aliases: Optional[Iterable[str]] = None,
    ) -> _T:
        ...

    @overload
    def __call__(
        self, /, *, name: str = "", aliases: Optional[Iterable[str]] = None
    ) -> Callable[[_T], _T]:
        ...

    def __call__(
        self,
        obj: object = _MISSING,
        /,
        *,
        name: str = "",
        aliases: Optional[Iterable[str]] = None,
    ) -> object:
        """Register one entry, or return a decorator when no entry is supplied."""
        if obj is _MISSING:
            return partial(self.__call__, name=name, aliases=aliases)

        self.__registry__.register(obj, name=name, aliases=aliases)
        return obj

    if TYPE_CHECKING:  # pragma: no cover
        # The implementations from _DictMixin work unchanged. Only their
        # return types differ from the heterogeneous RegistryDecorator.
        def __getitem__(self, key: str) -> _T:
            ...

        def values(self) -> ValuesView[_T]:
            ...

        def items(self) -> Generator[Tuple[str, _T], None, None]:
            ...

        @overload
        def get(self, key: str, default: None = None) -> Optional[_T]:
            ...

        @overload
        def get(self, key: str, default: str) -> _T:
            ...

        @overload
        def get(self, key: str, default: _D) -> Union[_T, _D]:
            ...

        def get(self, key: str, default: Any = None) -> Any:
            ...
