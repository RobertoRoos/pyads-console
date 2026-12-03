"""
A thin layer on top of pyads for some extra functionality.
"""

from abc import abstractmethod, ABC
from collections.abc import Iterable
from typing import Any

from pyads import AdsSymbol, Connection

NestedSymbol = AdsSymbol  # Create an alias just so we can be sure our injection worked


def magic_getter(self: NestedSymbol, name: str) -> Any:
    """__getattr__ fallback-getter that we inject into the symbol class."""
    assert self.name is not None
    child_name = self.name + "." + name
    return self._plc.get_symbol(child_name)


# def magic_dir(self: NestedSymbol) -> Iterable[str]:
#     """__dir__ override, enabling smart auto-complete for nested symbols."""
#     yield from super(self).__dir__()


NestedSymbol.__getattr__ = magic_getter
# NestedSymbol.__dir__ = magic_dir


class HasChildren(ABC):
    """Mix-in class for something that has children including tab-completion."""

    def __init__(self, *args, **kwargs) -> None:
        self._children: dict[str, Any] | None = None

        super().__init__(*args, **kwargs)

    @abstractmethod
    def _make_children(self) -> dict[str, Any]:
        pass

    @property
    def children(self) -> dict[str, Any]:
        if self._children is None:
            self._children = self._make_children()

        assert self._children is not None
        return self._children

    def __getattr__(self, name: str) -> Any:
        """Fallback getter for non-existent attributes.

        We will use this for implicit symbol-getting.
        """
        if name.startswith("_") or name == "children":
            msg = f"Unknown attribute '{name}'"
            raise AttributeError(msg)

        if child := self.children.get(name):
            return child

        msg = f"Failed to find child '{name}'"
        raise AttributeError(msg)

    def __dir__(self) -> Iterable[str]:
        return list(self.children.keys())
        #  + list(super().__dir__())
        # We dump the inherited __dir__ to only show our variables, which is cleaner for us


class NamespaceSymbol(HasChildren):
    """Fake symbol class.

    Namespaces (`MAIN`, `GVL_Something`, etc.) don't exist remotely as symbols, but for nested
    CLI access it is very useful to have something like them, so we create these intermediate
    objects.

    They are supposed to be mixed into lists with real symbols, but we don't inherit from it
    as this fake symbol won't make any connections.
    """

    def __init__(self, plc: NestedConnection, name: str) -> None:
        """

        :param plc: Connection
        :param name: Name of this thing (absolute)
        """
        super().__init__()

        self._plc = plc  # Just to keep the reference alive
        self._name = name

    def _make_children(self) -> dict[str, Any]:
        children = {}
        for name, sym in self._plc.symbols.items():
            prefix = self._name + "."
            if not name.startswith(prefix):
                continue

            name_rest = name.removeprefix(prefix)
            # So all children of a namespace must be real symbols:
            name_base, _, name_more = name_rest.partition(".")
            assert (
                not name_more
            ), f"'{name}' looks like another namespace instead of a symbol"
            children[name_base] = sym

        return children


class NestedConnection(Connection, HasChildren):
    """Sub-class of the payds connection.

    This version will also support date-type detection, used for finding nested symbols.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not hasattr(self, "_children"):
            # Multiple constructors tend to fail:
            HasChildren.__init__(self)

        self._data_types = None
        self._symbols: dict[str, NestedSymbol] | None = None

    @property
    def data_types(self):
        """Get all remote data-types (building this list only if needed)."""
        if self._data_types is None:
            pass

        return self._data_types

    @property
    def symbols(self) -> dict[str, NestedSymbol]:
        if self._symbols is None:
            self._symbols = {s.name: s for s in self.get_all_symbols()}

        assert self._symbols is not None
        return self._symbols

    def _make_children(self) -> dict[str, Any]:
        names: set[str] = {name.partition(".")[0] for name in self.symbols}
        return {name: NamespaceSymbol(self, name) for name in names}
