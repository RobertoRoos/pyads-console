"""
A thin layer on top of pyads for some extra functionality.

We kind of want to sub-class `AdsSymbol` and have that class used inside `pyads`, but there
is no easy way to do that. So instead, we patch the existing class manually.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Any, Self

from pyads import AdsSymbol, Connection
from pyads.constants import ADSIGRP_SYM_DT_UPLOAD, ADSIGRP_SYM_UPLOADINFO2

from pyads_console.ads_c_types import CUploadInfo2, DatatypeEntry, buffer_creator
from pyads_console.ads_settings import AdsSettings

ads_symbol_dir = AdsSymbol.__dir__  # Back-up the original method

NestedSymbol = AdsSymbol  # Create an alias just so we can be sure our injection worked


def magic_getter(self: NestedSymbol, name: str) -> Any:
    """__getattr__ fallback-getter that we inject into the symbol class."""
    if HasChildren.is_dunder(name):
        # No real why, but the auto-complete will try some undefined variables too
        return getattr(AdsSymbol, name)  # Just pass along to the parent
    assert self.name is not None
    child_name = self.name + "." + name
    return self._plc.get_symbol(child_name)


def magic_dir(self: NestedSymbol) -> Iterable[str]:
    """__dir__ override, enabling smart auto-complete for nested symbols."""
    if self.plc_type is not None or not isinstance(self.symbol_type, str):
        # Very likely a plain type (e.g. `FLOAT`), treat as normal:
        return ads_symbol_dir(self)

    # A little hacky, when the `plc_type` is a string it is almost certainly a custom
    # type (e.g. `FB_MyBlock`)
    data_type = self._plc.data_types[self.symbol_type]
    return [sub.name for sub in data_type.sub_items]


NestedSymbol.__getattr__ = magic_getter
NestedSymbol.__dir__ = magic_dir


class HasChildren(ABC):
    """Mix-in class for something that has children including tab-completion."""

    def __init__(self, *args, **kwargs) -> None:
        self._children: dict[str, Any] | None = None

        super().__init__(*args, **kwargs)

    @staticmethod
    def is_dunder(name: str) -> bool:
        """Identify magic python fields."""
        return name.startswith("__") and name.endswith("__")

    @abstractmethod
    def _make_children(self) -> dict[str, Any]:
        """Future method to prepare the children collection."""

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
        if self.is_dunder(name) or name in {"children", "_children"}:
            # Some interesting PLC variables will start with an underscore, so we cannot
            # just escape all names with leading underscores
            msg = f"Unknown attribute '{name}'"
            raise AttributeError(msg)

        if child := self.children.get(name):
            return child

        msg = f"Failed to find child '{name}'"
        raise AttributeError(msg)

    def __dir__(self) -> Iterable[str]:
        """Auto-complete helper."""
        return list(self.children.keys())  #  + list(super().__dir__())
        # We dump the inherited __dir__ to only show our variables, which is cleaner for us


class NestedConnection(Connection, HasChildren):
    """Sub-class of the payds connection.

    This version will also support date-type detection, used for finding nested symbols.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not hasattr(self, "_children"):
            # Multiple constructors tend to fail:
            HasChildren.__init__(self)

        self._data_types: dict[str, DatatypeEntry] | None = None
        self._symbols: dict[str, NestedSymbol] | None = None

    @classmethod
    def from_settings(cls, settings: AdsSettings) -> Self:
        return cls(
            ams_net_id=settings.ams_id_or_default,
            ams_net_port=settings.port_or_default,
            ip_address=settings.host_or_default,
        )

    @property
    def symbols(self) -> dict[str, NestedSymbol]:
        if self._symbols is None:
            self._symbols = {s.name: s for s in self.get_all_symbols()}  # type: ignore

        assert self._symbols is not None
        return self._symbols

    def _make_children(self) -> dict[str, Any]:
        names: set[str] = {name.partition(".")[0] for name in self.symbols}
        return {name: NamespaceSymbol(self, name) for name in names}

    @property
    def data_types(self) -> dict[str, DatatypeEntry]:
        """Get all PLC data-types."""
        if self._data_types is None:
            self._data_types = self._make_data_types()

        assert self._data_types is not None
        return self._data_types

    def _make_data_types(self) -> dict[str, DatatypeEntry]:
        # Info about the collection of symbols ("UPLOADINFO2")
        upload_info: CUploadInfo2 = self.read(
            ADSIGRP_SYM_UPLOADINFO2, 0x0, CUploadInfo2, return_ctypes=True
        )

        datatypes_list_raw = self.read(
            ADSIGRP_SYM_DT_UPLOAD,
            0x0,
            buffer_creator(upload_info.datatypes_size),  # type: ignore
            return_ctypes=True,
        )
        return {  # type: ignore
            d.name: d
            for d in DatatypeEntry.iter_from_buffer(
                datatypes_list_raw, upload_info.datatypes_count
            )
        }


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
