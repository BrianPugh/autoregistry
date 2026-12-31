"""Static type-safety assertions for the pydantic integration.

Checked by pyright only (see ``registry.py``'s module docstring for the
conventions used in this directory). These guard that the class-mode
self-type overrides on ``RegistryMeta`` survive the combined
``PydanticRegistryMeta`` metaclass.
"""

from typing import Any, Generic, Optional, TypeVar, assert_type

from pydantic import Field, PrivateAttr

from autoregistry.pydantic import BaseModel


class Sensor(BaseModel):
    reading: float


class Thermometer(Sensor):
    pass


def test_class_mode_lookup_returns_subclass_type() -> None:
    assert_type(Sensor["thermometer"], type[Sensor])
    assert_type(Sensor["thermometer"](reading=1.5), Sensor)
    assert_type(Sensor.get("thermometer"), Optional[type[Sensor]])
    assert_type(Sensor.get("missing", "thermometer"), type[Sensor])


def test_iteration_is_typed() -> None:
    for name, cls in Sensor.items():
        assert_type(name, str)
        assert_type(cls, type[Sensor])


def test_pydantic_fields_stay_typed() -> None:
    # Registry's dict-like interface must not degrade normal model typing.
    thermometer = Thermometer(reading=2.0)
    assert_type(thermometer, Thermometer)
    assert_type(thermometer.reading, float)
    Thermometer()  # pyright: ignore
    Thermometer(reading="invalid")  # pyright: ignore


def test_field_aliases_and_defaults() -> None:
    class Recorder(BaseModel):
        label: str = Field(alias="name")
        readings: list[float] = Field(default_factory=list)

    recorder = Recorder(name="air")
    assert_type(recorder.label, str)
    assert_type(recorder.readings, list[float])
    Recorder()  # pyright: ignore


def test_private_attributes_are_not_constructor_arguments() -> None:
    class Cache(BaseModel):
        size: int
        _entries: dict[str, int] = PrivateAttr()

    Cache(size=1)
    Cache(size=1, _entries={})  # pyright: ignore


def test_custom_init_can_forward_fields() -> None:
    class Probe(BaseModel):
        depth: int

        def __init__(self, depth: int, **data: Any) -> None:
            super().__init__(depth=depth, **data)

    assert_type(Probe(3).depth, int)


T = TypeVar("T")


class Box(BaseModel, Generic[T]):
    value: T


class IntBox(Box[int]):
    pass


assert_type(Box[int](value=42).value, int)
assert_type(IntBox(value=1).value, int)
assert_type(IntBox["child"], type[IntBox])
IntBox(value="bad")  # pyright: ignore
