import pytest

from autoregistry import KeyCollisionError, Registry


def test_ancestor_collision_leaves_parent_unchanged():
    class Root(Registry):
        pass

    class Branch(Root):
        pass

    class Existing(Root):
        pass

    with pytest.raises(KeyCollisionError):

        class Rejected(Branch, aliases=["unused", "existing"]):
            pass

    assert dict(Root.items()) == {"branch": Branch, "existing": Existing}
    assert not list(Branch)

    class Retry(Branch, name="rejected", aliases="unused"):
        pass

    assert Branch["unused"] is Root["rejected"] is Retry


def test_last_parent_collision_preserves_overwritten_entries():
    class Left(Registry, overwrite=True):
        pass

    class Right(Registry):
        pass

    class Original(Left, name="shared"):
        pass

    class Other(Right, name="shared"):
        pass

    with pytest.raises(KeyCollisionError):

        class Rejected(Left, Right, name="shared"):
            pass

    assert Left["shared"] is Original
    assert Right["shared"] is Other


def test_diamond_registers_each_alias_once():
    class Root(Registry):
        pass

    class Left(Root):
        pass

    class Right(Root):
        pass

    class Leaf(Left, Right, aliases=iter(["first", "second"])):
        pass

    for registry in (Left, Right, Root):
        assert registry["leaf"] is registry["first"] is registry["second"] is Leaf
