import inspect
import os
from abc import ABCMeta
from collections.abc import KeysView, ValuesView
from functools import partial
from inspect import ismodule
from pathlib import Path
from types import FunctionType, MethodType, ModuleType
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Generator,
    Iterable,
    List,
    Mapping,
    Optional,
    TypeVar,
    Union,
    cast,
    overload,
)

_R = TypeVar("_R", bound="Registry")
_T = TypeVar("_T")
_D = TypeVar("_D")

from .config import RegistryConfig
from .exceptions import (
    CannotDeriveNameError,
    CannotRegisterPythonBuiltInError,
    InvalidNameError,
    KeyCollisionError,
    ModuleAliasError,
    RegistryError,
)

if TYPE_CHECKING:  # pragma: no cover
    from typing import Dict, Set

DICT_METHODS = (
    "__getitem__",
    "__setitem__",
    "__iter__",
    "__len__",
    "__contains__",
    "__call__",
    "keys",
    "values",
    "items",
    "get",
    "unregister",
    "clear",
)


def _attribute_key(namespace: Mapping[str, Any], attribute: str, owner: str) -> str:
    """Read the key from this class body without falling back to a base class."""
    try:
        key = namespace[attribute]
    except KeyError:
        raise CannotDeriveNameError(
            f'{owner} must define "{attribute}" in its own class body.'
        ) from None
    if not isinstance(key, str) or not key:
        raise InvalidNameError(f"{attribute} must be a non-empty string")
    return key


def _is_reimport(existing_obj: Any, new_obj: Any) -> bool:
    """
    Detect if new_obj is a re-import of existing_obj.

    This handles the case where a module is imported multiple times
    (e.g., via importlib with different module names), causing the same
    class or function definition to execute multiple times.

    Criteria:
    - Both are classes, OR both are functions
    - Same __name__ and __qualname__
    - Same source file (realpath-normalized)
    - Different __module__ (indicates re-import with different module name)

    Line numbers are intentionally NOT checked to support hot-reload
    scenarios where the definition may move within the file.

    See: https://github.com/BrianPugh/belay/issues/181
    """
    both_classes = isinstance(existing_obj, type) and isinstance(new_obj, type)
    both_functions = isinstance(existing_obj, FunctionType) and isinstance(
        new_obj, FunctionType
    )

    if not (both_classes or both_functions):
        return False

    if existing_obj.__name__ != new_obj.__name__:
        return False

    if getattr(existing_obj, "__qualname__", None) != getattr(
        new_obj, "__qualname__", None
    ):
        return False

    # If __module__ is the same, these are two different definitions in the
    # same module execution, not a re-import. This distinguishes between:
    # - Re-import: same file loaded as "mod_v1" then "mod_v2" (different __module__)
    # - Collision: two `def foo()` in the same file/execution (same __module__)
    existing_module = getattr(existing_obj, "__module__", None)
    new_module = getattr(new_obj, "__module__", None)
    if existing_module == new_module:
        return False

    try:
        existing_file = os.path.realpath(inspect.getfile(existing_obj))
        new_file = os.path.realpath(inspect.getfile(new_obj))
    except (TypeError, OSError):
        # TypeError: Built-in or extension types
        # OSError: Source file unavailable (deleted, permissions, etc.)
        return False

    return existing_file == new_file


class _Registry(dict):
    """Unified container object for __registry__."""

    def __init__(self, config: RegistryConfig, name: str = "", base: bool = False):
        super().__init__()
        self.config = config
        self.name = name
        self.base = base
        # Only registrations with aliases need extra bookkeeping. All names
        # from one registration share a set, even if the value is reused.
        self._alias_groups: Dict[str, Set[str]] = {}

        # These will be populated later
        self._cls: Any = None

    @property
    def cls(self):
        return self._cls

    @cls.setter
    def cls(self, new_cls: type):
        if self._cls is not None:
            self._rereference(self._cls, new_cls)
        self._cls = new_cls

    def _rereference(self, old_cls: type, new_cls: type) -> None:
        """Recursively updates all registry references from ``old_cls`` to ``new_cls``."""
        # TODO: this could be optimized by only recursively apply to recursive parents
        # And not searching self at first _rereference iteration.
        for k, v in self.items():
            if v is old_cls:
                self[k] = new_cls

        for parent_registry in self.walk_parent_registries():
            parent_registry._rereference(old_cls, new_cls)

    def walk_parent_registries(self) -> Generator["_Registry", None, None]:
        """Iterates over immediate parenting classes and returns their ``_Registry``."""
        for parent_cls in self.cls.__bases__:
            try:
                parent_registry = parent_cls.__registry__
            except AttributeError:
                # Not a Registry object
                continue

            if parent_registry.base:
                # Never register to base registry classes (e.g. Registry, pydantic.BaseModel).
                continue

            yield parent_registry

    def _registration_targets(self, root: bool) -> Generator["_Registry", None, None]:
        """Visit each receiving registry once, including shared ancestors."""
        pending: List[_Registry] = [self]
        seen = set()
        while pending:
            registry = pending.pop()
            if id(registry) in seen:
                continue
            seen.add(id(registry))
            yield registry

            # The initial registration always reaches the direct parents.
            direct = root and registry is self
            if registry.cls is not None and (direct or registry.config.recursive):
                for parent in registry.walk_parent_registries():
                    if direct or parent.config.recursive:
                        pending.append(parent)

    def register(
        self,
        obj: Any,
        name: str = "",
        aliases: Union[str, None, Iterable[str]] = None,
        root: bool = False,
    ):
        """Register an object to a registry, subject to configuration.

        Parameters
        ----------
        obj: object
            object to store and attempt to auto-derive name from.
        name: str
            If provided, register ``obj`` to this name; overrides checks.
            If not provided, name will be auto-derived from ``obj`` via ``format``.
        aliases: Union[str, None, Iterable[str]]
            If provided, also register ``obj`` to these strings.
            Not subject to configuration rules.
        root: bool
            Set to ``True`` when calling initial ``__register__``.
            Force register to immediate parent(s).
        """
        # Derive/Validate Name
        if not name:
            try:
                name = str(obj.__name__)
            except AttributeError as e:
                raise CannotDeriveNameError(
                    f"Cannot derive name from a bare {type(obj)}."
                ) from e
            name = self.config.format(name)

        if isinstance(aliases, str):
            aliases = [aliases]
        else:
            aliases = list(aliases) if aliases is not None else []

        # Check the whole hierarchy before changing any registry.
        pending = [
            (registry, registry._registration_keys(obj, name, aliases))
            for registry in self._registration_targets(root)
            # A decorator registry has no owning class to skip.
            if registry.cls is None
            or obj is not registry.cls
            or registry.config.register_self
        ]

        if not pending:
            # A root class still validates its name and aliases without a parent.
            self._registration_keys(obj, name, aliases)

        for registry, keys in pending:
            group = set(keys) if len(keys) > 1 else None
            for key in keys:
                # Overwrites and re-imports move only the affected names.
                previous = registry._alias_groups.pop(key, None)
                if previous is not None:
                    previous.remove(key)
                if group is not None:
                    registry._alias_groups[key] = group
                registry[key] = obj

    def _check_removal(self) -> None:
        if not self.config.allow_removal:
            raise RegistryError("Cannot remove entries with allow_removal=False.")

    def unregister(self, name: str) -> None:
        self._check_removal()
        key = name if self.config.case_sensitive else name.lower()
        for member in self._alias_groups.get(key, (key,)):
            del self[member]
            self._alias_groups.pop(member, None)

    def clear(self) -> None:
        self._check_removal()
        self._alias_groups.clear()
        super().clear()

    def _registration_keys(self, obj: Any, name: str, aliases: List[str]) -> List[str]:
        """Check the name and aliases against this registry's configuration."""
        config = self.config
        # Each receiving registry reads its own attribute; parents may differ.
        attribute = config.key_attribute
        if attribute is not None and obj is not self.cls:
            name = _attribute_key(vars(obj), attribute, obj.__name__)

        if not config.case_sensitive:
            name = name.lower()
            aliases = [alias.lower() for alias in aliases]

        if len(set(aliases)) != len(aliases):
            raise KeyCollisionError("Cannot provide multiple aliases with same name.")

        # A redundant alias for the primary name is allowed.
        keys = aliases if name in aliases else [name, *aliases]
        for key in keys:
            if config.split_keys and ("." in key or "/" in key):
                raise InvalidNameError(f'Key "{key}" cannot contain "." or "/".')
            if (
                not config.overwrite
                and key in self
                and (attribute is not None or not _is_reimport(self[key], obj))
            ):
                raise KeyCollisionError(f'"{key}" already registered to {self}')
        return keys


class _DictMixin:
    """Dict-like methods for a registry-based class."""

    __registry__: _Registry

    def __getitem__(self, key: str) -> Any:
        # The registry may hold arbitrary registered objects (classes *or*
        # functions), so the value type is intentionally ``Any``.
        return self.__registry__.config.getitem(self.__registry__, key)

    def __setitem__(self, key: str, value: Any):
        if type(self) is RegistryDecorator:
            self.__registry__.register(value, key, root=True)
        else:
            raise RegistryError("Cannot directly setitem on a Registry subclass.")

    def __iter__(self) -> Generator[str, None, None]:
        yield from self.__registry__

    def __len__(self) -> int:
        return len(self.__registry__)

    def __contains__(self, key: str) -> bool:
        try:
            self.__registry__.config.getitem(self.__registry__, key)
        except KeyError:
            return False
        return True

    def keys(self) -> "KeysView[str]":
        return self.__registry__.keys()

    def values(self) -> "ValuesView[Any]":
        # Registries hold arbitrary registered objects (classes or functions).
        return self.__registry__.values()

    def items(self) -> "Generator[tuple[str, Any], None, None]":
        yield from self.__registry__.items()

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            pass
        if isinstance(default, str):
            return self[default]
        else:
            return default

    def unregister(self, name: str) -> None:
        """Remove a local registration by its name or any of its aliases.

        Only names still belonging to that registration are removed. Other
        registries, including parents and children, are left unchanged.

        Raises
        ------
        RegistryError
            If ``allow_removal=False``. This check precedes the key lookup.
        KeyError
            If the name is not a direct key of this registry.
        """
        self.__registry__.unregister(name)

    def clear(self) -> None:
        """Remove all local registrations and their aliases.

        Raises
        ------
        RegistryError
            If ``allow_removal=False``.
        """
        self.__registry__.clear()


class MethodDescriptor:
    """
    Non-data-descriptor that dispatches depending if it was called from a Class or an instance.
    """

    def __init__(self, user_method, registry_method):
        self.user_method = user_method
        self.registry_method = registry_method

    def __get__(self, obj, objtype):
        if obj is None:
            # invoked from class
            return MethodType(self.registry_method, objtype)
        else:
            # invoked from instance of class
            return MethodType(self.user_method, obj)


class RegistryMeta(ABCMeta, _DictMixin):
    __registry__: _Registry

    if TYPE_CHECKING:
        # Class-mode lookups (e.g. ``MyRegistry["name"]``) resolve here, on the
        # metaclass. The registered values are always subclasses of the registry
        # class, so report them as ``type[MyRegistry]`` via a self-type rather
        # than the ``Any`` used by _DictMixin. These are type-only overrides; the
        # runtime implementations are inherited from _DictMixin. Instance and
        # decorator registries (RegistryDecorator) keep the ``Any`` returns,
        # since those hold arbitrary callables.
        def __getitem__(cls: "type[_T]", key: str) -> "type[_T]":
            ...

        def values(cls: "type[_T]") -> "ValuesView[type[_T]]":
            ...

        def items(cls: "type[_T]") -> "Generator[tuple[str, type[_T]], None, None]":
            ...

        # A string default is a fallback key. Both lookups return a registered
        # subclass, and missing both keys raises KeyError.
        # mypy rejects the ``cls``-typed overloads as an override of
        # ``_DictMixin.get`` (it binds ``type[_T]`` to ``type[Never]``), even
        # though the equivalent non-overloaded self-types above pass.
        @overload  # type: ignore[override]
        def get(cls: "type[_T]", key: str) -> "Optional[type[_T]]":
            ...

        @overload
        def get(cls: "type[_T]", key: str, default: str) -> "type[_T]":
            ...

        @overload
        def get(cls: "type[_T]", key: str, default: "_D") -> "Union[type[_T], _D]":
            ...

        def get(cls: "type[_T]", key: str, default: Any = None) -> Any:
            ...

    def __new__(
        cls,
        cls_name,
        bases,
        namespace,
        name: Union[str, None] = None,
        aliases: Union[str, None, Iterable[str]] = None,
        skip: bool = False,
        base: bool = False,
        **config,
    ):
        """Create Class Constructor.

        Parameters
        ----------
        name : str or None
            Override the derived class name. A parent's ``key_attribute``
            takes precedence over this override.
        aliases : str or list or None
            Additionally, register this class under these string(s).
        skip : bool
            Do **not** register this class to the appropriate registry(s).
        base : bool
            Mark this class as a base registry class.
            Subclasses will not be registered to a base registry class.
        """
        # Manipulate namespace instead of modifying attributes after calling __new__ so
        # that hooks like __init_subclass__ have appropriately set registry attributes.
        # Each subclass gets its own registry.

        # Copy the nearest parent config
        if "__registry__" in namespace:
            # Some class construction libraries, like ``attrs``, will recreate a class.
            # In these situations, the old-class will have it's attributes (like the __registry__
            # object) passed in via the ``namespace``.
            new_cls = super().__new__(cls, cls_name, bases, namespace)
            new_cls.__registry__.cls = new_cls

            return new_cls
        else:
            for parent_cls in bases:
                try:
                    registry_config = parent_cls.__registry__.config.copy()
                    break
                except AttributeError:
                    pass
            else:
                # No parent config, create a new one from scratch.
                namespace["__registry__"] = _Registry(
                    RegistryConfig(**config), base=base
                )
                new_cls = super().__new__(cls, cls_name, bases, namespace)
                return new_cls

        # Derive registry name before updating registry config, since a classes own name is
        # subject to it's parents configuration, not its own.
        # A missing attribute is reported during registration, so classes that
        # are never registered (``skip=True``, children of a base class) are exempt.
        key_attribute = registry_config.key_attribute
        if key_attribute is not None and key_attribute in namespace:
            name = _attribute_key(namespace, key_attribute, cls_name)
        registry_name = registry_config.format(cls_name) if name is None else name

        registry_config.update(config)

        namespace["__registry__"] = _Registry(
            registry_config, name=registry_name, base=base
        )

        if namespace["__registry__"].config.redirect:
            for method_name in DICT_METHODS:
                if method_name in namespace and not isinstance(
                    namespace[method_name], (staticmethod, classmethod)
                ):
                    namespace[method_name] = MethodDescriptor(
                        namespace[method_name], getattr(cls, method_name)
                    )

        # We cannot defer class creation any further.
        # This will call hooks like __init_subclass__
        new_cls = super().__new__(cls, cls_name, bases, namespace)
        new_cls.__registry__.cls = new_cls

        if skip:
            return new_cls

        # Register to parent(s)
        new_cls.__registry__.register(
            new_cls,
            name=new_cls.__registry__.name,
            aliases=aliases,
            root=True,  # Always register to direct parents
        )

        return new_cls

    def __repr__(cls):
        try:
            return f"<{cls.__name__}: {list(cls.__registry__.keys())}>"
        except Exception:
            return super().__repr__()


class Registry(metaclass=RegistryMeta, base=True):
    # The dict-like interface (``__getitem__``, ``values``, ``keys``, ...) is
    # provided by ``_DictMixin`` on the metaclass ``RegistryMeta``, so it is
    # available for class-level access (e.g. ``MyRegistry.values()``). It is
    # intentionally *not* re-declared here: bare ``Callable`` annotations on the
    # class body shadow the metaclass methods and break class-level access under
    # pyright ("missing self/cls" on ``type[MyRegistry]``).
    def __new__(cls: "type[_R]", *args, **kwargs) -> "_R":
        if cls is Registry:
            # A bare ``Registry()`` is being explicitly created for decorating.
            # At runtime this is a ``RegistryDecorator``; for typing purposes it
            # is reported as ``Registry`` (callers that want the decorator
            # interface should ``cast`` to ``RegistryDecorator``), so that
            # subclass instantiation (e.g. ``MyRegistry()``) stays correctly typed.
            return cast("_R", object.__new__(RegistryDecorator))
        else:
            # Registry is being subclassed
            return cast("_R", object.__new__(cls))


class RegistryDecorator(Registry, _DictMixin, skip=True):
    __name__: str

    def __init__(
        self,
        objs: Union[Callable, ModuleType, list, tuple, None] = None,
        /,
        **config,
    ):
        """Create a Registry for decorating."""
        if config.get("key_attribute") is not None:
            raise TypeError(
                "key_attribute reads a key from a class body, so it is only "
                "supported on Registry classes."
            )
        # overwrite the registry data so its independent
        # of the Registry object.
        self.__registry__ = _Registry(RegistryConfig(**config))

        if objs is None:
            objs = []
        elif not isinstance(objs, (tuple, list)):
            objs = [objs]

        for obj in objs:
            self(obj)

    # Decorating returns the registered object unchanged, so report ``_T``
    # rather than ``Any`` to preserve the decorated function/class signature.
    @overload
    def __call__(
        self,
        obj: _T,
        /,
        *,
        name: str = "",
        aliases: Union[str, None, Iterable[str]] = None,
    ) -> _T:
        ...

    @overload
    def __call__(
        self,
        obj: None = None,
        /,
        *,
        name: str = "",
        aliases: Union[str, None, Iterable[str]] = None,
    ) -> "Callable[[_T], _T]":
        ...

    def __call__(
        self,
        obj: Any = None,
        /,
        *,
        name: str = "",
        aliases: Union[str, None, Iterable[str]] = None,
    ) -> Any:
        config = self.__registry__.config

        if obj is None:
            # Was called @my_registry(**config_params)
            # Maybe copy config and update and pass it through
            return partial(self.__call__, name=name, aliases=aliases)

        if not ismodule(obj):
            self.__registry__.register(obj, name=name, aliases=aliases)
            return obj

        if aliases:
            raise ModuleAliasError

        if not config.split_keys and config.recursive:
            raise TypeError(
                "split_keys=False cannot be combined with recursive module registration: "
                "submodules are addressed with dotted keys. Set recursive=False."
            )

        try:
            obj_file = obj.__file__
        except AttributeError:
            obj_file = None
        if obj_file is None:
            raise CannotRegisterPythonBuiltInError(
                f"Cannot register Python BuiltIn {obj}"
            )

        obj_folder = str(Path(obj_file).parent)
        # Skip private and magic attributes
        elem_names = [x for x in dir(obj) if not x.startswith("_")]
        for elem_name in elem_names:
            handle = getattr(obj, elem_name)
            if ismodule(handle):
                if not config.recursive:
                    continue
                try:
                    handle_file = handle.__file__
                except AttributeError:
                    handle_file = None

                if handle_file is None:  # handle is a python built-in
                    continue

                handle_folder = str(Path(handle_file).parent)
                if not handle_folder.startswith(obj_folder):
                    # Only traverse direct submodules
                    continue

                subregistry = RegistryDecorator(**config.asdict())
                subregistry(handle)
                name = subregistry.__registry__.config.format(elem_name)
                self(subregistry, name=name)
            else:
                name = self.__registry__.config.format(elem_name)
                self(handle, name=name)

        return obj

    def __repr__(self):
        return f"<Registry: {list(self.__registry__.keys())}>"
