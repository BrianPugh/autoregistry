from abc import ABC, abstractmethod
from typing import ClassVar

import pytest
from attrs import frozen

from autoregistry import (
    CannotDeriveNameError,
    InvalidNameError,
    KeyCollisionError,
    Registry,
    RegistryDecorator,
    RegistryMeta,
)


def test_key_attribute_with_abstract_base():
    class Site(
        ABC, metaclass=RegistryMeta, key_attribute="SOURCE_ID", case_sensitive=True
    ):
        SOURCE_ID: ClassVar[str]

        @abstractmethod
        def download(self) -> str:
            pass

    class AbstractSite(Site):
        SOURCE_ID = "EXAMPLE"
        host = "example.org"

    class ConcreteSite(AbstractSite):
        SOURCE_ID = "example"

        def download(self) -> str:
            return self.host

    assert Site["EXAMPLE"] is AbstractSite
    assert Site["example"] is AbstractSite["example"] is ConcreteSite
    assert ConcreteSite().download() == "example.org"
    assert ConcreteSite.__registry__.name == "example"


def test_every_subclass_must_define_its_own_key():
    class Base(Registry, key_attribute="code"):
        pass

    class Parent(Base):
        code = "parent"

    with pytest.raises(CannotDeriveNameError, match="code"):

        class Missing(Base):
            pass

    with pytest.raises(CannotDeriveNameError, match="code"):

        class Inherited(Parent, name="override"):
            pass

    with pytest.raises(CannotDeriveNameError, match="code"):

        class Annotation(Parent):
            code: ClassVar[str]

    with pytest.raises(InvalidNameError, match="code"):

        class Empty(Parent):
            code = ""

    assert list(Base) == ["parent"]
    assert not list(Parent)


def test_key_attribute_uses_literal_values_and_aliases():
    class Site(Registry, key_attribute="code", split_keys=False, prefix="Web"):
        pass

    class Example(Site, name="ignored", aliases="CDN/Files"):
        code = "Files.Example"

    assert Site.get("FILES.example") is Example
    assert Site["cdn/files"] is Example
    assert Example.code == "Files.Example"
    assert "ignored" not in Site
    assert list(Site) == ["files.example", "cdn/files"]


def test_attribute_collision_preserves_all_registries():
    class Base(Registry, key_attribute="code"):
        pass

    class First(Base):
        code = "EXISTING"

    class Second(Base):
        code = "other"

    with pytest.raises(KeyCollisionError):

        class Duplicate(Second):
            code = "existing"

    with pytest.raises(KeyCollisionError):

        class Reuse(First):
            code = "EXISTING"

    assert Base["EXISTING"] is First
    assert not list(First)
    assert not list(Second)


def test_key_attribute_overwrite():
    class Base(Registry, key_attribute="code", overwrite=True):
        pass

    class First(Base):
        code = "one"

    class Second(Base):
        code = "one"

    assert Base["one"] is Second


def test_key_attribute_in_second_parent():
    class Plain(Registry):
        pass

    class Keyed(Registry, key_attribute="code"):
        pass

    with pytest.raises(CannotDeriveNameError, match="code"):

        class Missing(Plain, Keyed):
            pass

    assert not list(Plain)
    assert not list(Keyed)

    class Both(Plain, Keyed):
        code = "both-id"

    assert Keyed["both-id"] is Both


def test_key_attribute_on_rebuilt_class():
    class Base(Registry, key_attribute="code"):
        code: ClassVar[str]

    @frozen
    class Entry(Base):
        code: ClassVar[str] = "item"
        value: int

    assert Base["item"] is Entry
    assert Entry(7).value == 7


def test_each_parent_uses_its_own_key():
    class ByCode(Registry, key_attribute="code", case_sensitive=True):
        pass

    class BySlug(Registry, key_attribute="slug"):
        pass

    class Item(ByCode, BySlug):
        code = "TX"
        slug = "Texas"

    assert ByCode["TX"] is BySlug["texas"] is Item
    with pytest.raises(KeyCollisionError):

        class Rejected(ByCode, BySlug):
            code = "OTHER"
            slug = "TEXAS"

    assert list(ByCode) == ["TX"]
    assert list(BySlug) == ["texas"]


def test_key_attribute_preserves_explicit_id_on_reimport(monkeypatch):
    class Base(Registry, key_attribute="code"):
        pass

    class Original(Base):
        code = "original"

    monkeypatch.setattr("autoregistry._registry._is_reimport", lambda *args: True)
    with pytest.raises(KeyCollisionError):

        class Duplicate(Base):
            code = "original"

    assert Base["original"] is Original


def test_case_insensitive_ancestor_of_keyed_class():
    class Root(Registry):
        pass

    class Keyed(Root, key_attribute="code", case_sensitive=True):
        pass

    class First(Keyed, aliases="US"):
        code = "USA"

    assert Keyed["USA"] is Root["USA"] is Root["us"] is First
    assert "usa" not in Keyed

    with pytest.raises(KeyCollisionError):

        class Duplicate(Keyed):
            code = "usa"

    assert list(Keyed) == ["USA", "US"]
    assert Root["usa"] is First


def test_key_attribute_conflicting_with_registry_method():
    class Base(Registry, key_attribute="keys"):
        pass

    with pytest.raises(InvalidNameError, match="keys"):

        class Entry(Base):
            keys = "item"

    assert not list(Base)


def test_skipped_class_does_not_need_a_key():
    class Base(Registry, key_attribute="code"):
        pass

    class Abstract(Base, skip=True):
        pass

    class Concrete(Abstract):
        code = "concrete"

    assert list(Base) == ["concrete"]
    assert Abstract["concrete"] is Concrete

    with pytest.raises(CannotDeriveNameError, match="Missing"):

        class Missing(Abstract):
            pass


def test_key_attribute_rejected_for_decorator_registries():
    with pytest.raises(TypeError, match="key_attribute"):
        RegistryDecorator(key_attribute="code")

    with pytest.raises(TypeError, match="key_attribute"):
        Registry(key_attribute="code")


def test_child_of_base_class_does_not_need_a_key():
    class Base(Registry, base=True, key_attribute="code"):
        pass

    class Family(Base):
        pass

    class Member(Family):
        code = "member"

    assert list(Family) == ["member"]

    with pytest.raises(CannotDeriveNameError, match="Missing"):

        class Missing(Family):
            pass

    assert list(Family) == ["member"]
