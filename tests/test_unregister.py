"""Removing an entry affects only its surviving names in one registry."""

import pytest

from autoregistry import (
    KeyCollisionError,
    Registry,
    RegistryDecorator,
    RegistryError,
    RegistryMeta,
)


def test_disabling_removal_keeps_names_and_aliases_reserved():
    registry = RegistryDecorator(allow_removal=False)
    registry(1, name="main", aliases=["alias"])

    for key in ("main", "ALIAS", "missing"):
        with pytest.raises(RegistryError, match="allow_removal"):
            registry.unregister(key)
    with pytest.raises(RegistryError, match="allow_removal"):
        registry.clear()

    with pytest.raises(KeyCollisionError):
        registry["alias"] = 2
    registry["new"] = 3
    assert dict(registry.items()) == {"main": 1, "alias": 1, "new": 3}


def test_overwrite_is_independent_of_removal():
    registry = RegistryDecorator(overwrite=True, allow_removal=False)
    registry["key"] = 1
    registry["key"] = 2
    with pytest.raises(RegistryError):
        registry.unregister("key")
    assert registry["key"] == 2


def test_subclass_can_override_removal_for_its_own_registry():
    class Root(Registry, allow_removal=False):
        pass

    class Parent(Root):
        pass

    class Child(Parent, allow_removal=True):
        pass

    class Leaf(Child):
        pass

    Child.unregister("leaf")
    assert not Child
    with pytest.raises(RegistryError):
        Parent.unregister("leaf")
    with pytest.raises(RegistryError):
        Root.clear()
    assert Root["leaf"] is Parent["leaf"] is Leaf


@pytest.mark.parametrize("name", ["main", "SECOND", "third"])
def test_unregister_by_name_or_alias(name):
    registry = RegistryDecorator()
    keys = registry.keys()
    values = registry.values()
    handler = object()
    registry(handler, name="Main", aliases=["second", "third"])
    registry(handler, name="other")

    registry.unregister(name)
    assert list(keys) == ["other"]
    assert list(values) == [handler]
    with pytest.raises(KeyError):
        registry.unregister(name)

    registry["main"] = None
    registry.unregister("main")
    assert registry["other"] is handler


def test_overwriting_one_name_detaches_it_even_with_the_same_value():
    registry = RegistryDecorator(overwrite=True)
    handler = object()
    registry(handler, name="a", aliases=["b", "c"])
    registry(handler, name="b", aliases=["d"])
    registry["c"] = None

    registry.unregister("a")
    assert registry["b"] is registry["d"] is handler
    assert registry["c"] is None
    registry.unregister("d")
    assert list(registry) == ["c"]


def test_failed_registration_and_clear_do_not_leave_aliases():
    registry = RegistryDecorator()
    registry(1, name="a", aliases="b")
    with pytest.raises(KeyCollisionError):
        registry(2, name="c", aliases=["a"])
    registry.unregister("b")
    assert not registry

    registry(3, name="a", aliases="b")
    registry.clear()
    registry["a"] = 4
    registry["b"] = 5
    registry.unregister("a")
    assert registry["b"] == 5


def test_unregister_never_mutates_a_nested_registry():
    outer = RegistryDecorator()
    inner = RegistryDecorator()
    inner["item"] = 1
    outer["inner"] = inner

    assert outer["inner.item"] == 1
    with pytest.raises(KeyError):
        outer.unregister("inner.item")
    outer.unregister("inner")
    assert inner["item"] == 1


def test_literal_keys_and_case_sensitivity():
    registry = RegistryDecorator(split_keys=False, case_sensitive=True)
    registry(1, name="A.B", aliases=["a/b"])
    registry["a.b"] = 2
    with pytest.raises(KeyError):
        registry.unregister("A/B")
    registry.unregister(name="a/b")
    assert list(registry) == ["a.b"]


def test_class_unregister_is_local_even_with_shared_ancestors():
    class Root(metaclass=RegistryMeta):
        pass

    class Left(Root):
        pass

    class Right(Root):
        pass

    class Leaf(Left, Right, aliases=["x", "y"]):
        pass

    Left.unregister("X")
    assert not Left
    assert Root["leaf"] is Right["y"] is Leaf
    Root.unregister("leaf")
    assert list(Root) == ["left", "right"]
    assert Root["right.x"] is Leaf
    with pytest.raises(KeyError):
        Root.unregister("right.x")
    assert Right["leaf"] is Leaf


def test_each_parent_uses_its_own_key_and_case_rules():
    class A(Registry, key_attribute="code", case_sensitive=True):
        pass

    class B(Registry, key_attribute="label"):
        pass

    class C(A, B, aliases=["Alias"]):
        code = "Foo"
        label = "Bar"

    with pytest.raises(KeyError):
        A.unregister("foo")
    A.unregister("Foo")
    assert not A
    assert B["BAR"] is B["alias"] is C
    B.unregister("alias")
    assert not B


def test_self_registration_and_parent_are_independent():
    class Root(Registry, register_self=True):
        pass

    class Child(Root, aliases=["local"]):
        pass

    Child.unregister("local")
    assert not Child
    assert Root["child"] is Root["local"] is Child


def test_instance_method_and_class_registry_are_independent():
    class Base(Registry):
        def unregister(self):
            return 42

    class Child(Base):
        pass

    assert Base().unregister() == 42
    Base.unregister("child")  # pyright: ignore[reportCallIssue, reportArgumentType]
    assert not Base
