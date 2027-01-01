import warnings
from types import MethodType
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel as PydanticBaseModel
from pydantic import Field, PrivateAttr
from typing_extensions import dataclass_transform

from ._registry import (
    DICT_METHODS,
    MethodDescriptor,
    Registry,
    RegistryMeta,
    _force_truthy,
)

if TYPE_CHECKING:
    # ``type(PydanticBaseModel)`` is opaque to static type checkers (mypy
    # rejects a variable as a base class). Import the real metaclass for
    # analysis only; at runtime it is derived from the public API to avoid
    # depending on pydantic's private module layout.
    from pydantic._internal._model_construction import (
        ModelMetaclass as PydanticBaseModelMetaclass,
    )
else:
    PydanticBaseModelMetaclass = type(PydanticBaseModel)


def _is_collecting_fields(cls) -> bool:
    """Check if Pydantic has yet to read the fields of a newly created model.

    ``__registry__.cls`` is set once the class exists, so ``__init_subclass__`` hooks
    can still use the registry methods.
    """
    return cls.__registry__.cls is cls and "__pydantic_fields__" not in vars(cls)


class _RegistryMethod:
    """Registry method that is hidden while Pydantic collects a model's fields.

    Pydantic treats ``getattr(cls, field_name)`` as the field's default value, so a
    visible registry method would replace the default of a field with the same name.
    """

    def __init__(self, method):
        self.method = method

    def __get__(self, cls, metacls):
        if cls is None:
            return self.method
        if _is_collecting_fields(cls):
            raise AttributeError(self.method.__name__)
        return MethodType(self.method, cls)


class _FieldDescriptor(MethodDescriptor):
    """Expose the class body's own value while Pydantic collects a model's fields."""

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype):
        if obj is None and _is_collecting_fields(objtype):
            if vars(objtype).get(self.name) is self:
                return self.user_method
            raise AttributeError(self.name)
        return super().__get__(obj, objtype)


class _ModelRegistryMeta(RegistryMeta):
    """Create the class object with normal registry truthiness.

    ``PydanticRegistryMeta`` makes empty registries truthy while Pydantic's metaclass
    runs. That metaclass calls this one to create the class object, which also runs the
    user's ``__init_subclass__`` hooks. Those hooks should see an empty registry as
    falsy, so the override is switched off for this step.
    """

    def __new__(mcs, *args, **kwargs):  # noqa: N804
        with _force_truthy(False):
            return super().__new__(mcs, *args, **kwargs)


# mypy only honors ``dataclass_transform`` when it is referenced by its canonical
# name, so this alias applies the transform for pyright while hiding it from mypy.
# pydantic's mypy plugin only neutralizes the transform on pydantic's own
# ``ModelMetaclass``; one visible on a subclass would override the plugin's
# constructor and reject valid calls (``validation_alias``, ``extra="allow"``, ...).
_pyright_dataclass_transform = dataclass_transform


@_pyright_dataclass_transform(
    kw_only_default=True, field_specifiers=(Field, PrivateAttr)
)
class PydanticRegistryMeta(PydanticBaseModelMetaclass, _ModelRegistryMeta):
    """Metaclass that combines Pydantic's ModelMetaclass with AutoRegistry's RegistryMeta."""

    _method_descriptor = _FieldDescriptor

    def __new__(mcs, cls_name, bases, namespace, **kwargs):  # noqa: N804
        # A field may intentionally share its name with a registry method.
        with warnings.catch_warnings():
            for method_name in DICT_METHODS:
                warnings.filterwarnings(
                    "ignore",
                    message=rf'Field name "{method_name}" .* shadows an attribute in parent',
                    category=UserWarning,
                )
            # Pydantic does ``if not candidate`` on base classes when resolving the
            # inheritance order, which mistakes an empty registry for ``None``.
            with _force_truthy(True):
                return super().__new__(mcs, cls_name, bases, namespace, **kwargs)


for _name in DICT_METHODS:
    if not _name.startswith("_"):  # Pydantic fields cannot start with an underscore.
        setattr(
            PydanticRegistryMeta,
            _name,
            _RegistryMethod(getattr(PydanticRegistryMeta, _name)),
        )


class BaseModel(
    PydanticBaseModel,
    Registry,
    metaclass=PydanticRegistryMeta,
    base=True,  # type: ignore[call-arg]
):
    """Base class combining Pydantic's BaseModel with AutoRegistry."""

    if TYPE_CHECKING:
        # The metaclass's ``dataclass_transform`` would otherwise synthesize a
        # field-less ``__init__`` here, rejecting ``super().__init__(**data)``
        # calls from subclasses that define their own ``__init__``.
        def __init__(self, /, **data: Any) -> None:
            ...


__all__ = ["PydanticRegistryMeta", "BaseModel"]
