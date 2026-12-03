"""
Extra classes to help us interface with raw ADS values.
"""

import ctypes
import functools
from abc import ABC
from collections.abc import Callable, Generator
from typing import ClassVar, Self


class CUploadInfo2(ctypes.Structure):
    """'Meta' structure about the active PLC program."""

    _fields_ = [
        ("symbols_count", ctypes.c_uint32),
        # Number of remote symbols (base symbols only)
        ("symbols_size", ctypes.c_uint32),
        # Total size in bytes of the combined symbols info
        ("datatypes_count", ctypes.c_uint32),  # Number of remote datatypes
        ("datatypes_size", ctypes.c_uint32),
        # Total size in bytes of the combined DT info
        ("max_dynamic_symbols", ctypes.c_uint32),  # ???
        ("used_dynamic_symbols", ctypes.c_uint32),  # ???
    ]


class CAdsSymbolEntry(ctypes.Structure):
    """Rough structure of the info kept about a single symbol.

    Note: each symbol info entry has a variable length! The name, type and comment
    are strings each of variable length.
    """

    _fields_ = [
        ("entry_length", ctypes.c_uint32),  # Total size in bytes of this entry
        ("index_group", ctypes.c_uint32),  # Indices of this symbol
        ("index_offset", ctypes.c_uint32),
        ("size", ctypes.c_uint32),  # Size in bytes of the referenced symbol
        ("datatype", ctypes.c_uint32),
        # Type-ID of the type of this symbol (`ADSDATATYPEID`)
        ("flags", ctypes.c_uint32),  # ???
        ("length_name", ctypes.c_uint16),  # Lengths of 'name', 'type' and 'comment'
        ("length_type", ctypes.c_uint16),
        ("length_comment", ctypes.c_uint16),
        # name (variable)
        # type (variable)
        # comment (variable)
    ]


class CDatatypeEntry(ctypes.Structure):
    """Info about a single remote data-type.

    Note: each data-type entry has a variable length! The name, type, comment, array-info and
    sub-items are each of variable length.

    Subitems will always duplicate the items also listed under the root! Although some info
    might be organized differently.
    For a root item, `type` is empty and `name` contains the type name.
    For a sub-item, `type` will contain the type name while `name` contains the variable name
    of this thing in the parent.
    Though `type` can also be used for root item for a linked type, e.g. `REFERENCE`s

    Sub-items never nest past one level. E.g. a child FB will never list any sub-items, even
    if it has them.
    """

    _fields_ = [
        ("entry_length", ctypes.c_uint32),  # Total size in bytes of this entry
        ("version", ctypes.c_uint32),
        ("hash_value", ctypes.c_uint32),  # Index of a sub-item in the parent item
        ("base_hash_value", ctypes.c_uint32),
        ("size", ctypes.c_uint32),  # Size of this datatype (in bytes)
        ("offset", ctypes.c_uint32),  # Offset of this type inside its parent (in bytes)
        ("datatype", ctypes.c_uint32),  # Type-ID (same as in SymbolEntry)
        ("flags", ctypes.c_uint32),
        ("length_name", ctypes.c_uint16),  # Lengths of 'name', 'type' and 'comment'
        ("length_type", ctypes.c_uint16),
        ("length_comment", ctypes.c_uint16),
        ("length_array_dims", ctypes.c_uint16),  # Number of array dimensions
        ("length_sub_items", ctypes.c_uint16),  # Number of sub-items
        # name (variable)
        # type (variable)
        # comment (variable)
        # array sizes (variable)
        # sub-items (variable)
    ]


class CDatatypeArrayInfo(ctypes.Structure):
    """Info about an individual array dimension."""

    _fields_ = [
        ("lower_bound", ctypes.c_uint32),
        ("elements", ctypes.c_uint32),
    ]


class EntryBase(ABC):
    """Helping base class for anything entry-like."""

    STRUCTURE_TYPE: ClassVar[type[ctypes.Structure]] = ctypes.Structure
    OFFSET_DYNAMIC: int = 0  # Byte offset of the dynamic segment

    def __init__(self, source: ctypes.Array, offset: int = 0) -> None:
        self._source = source
        self._offset = offset
        self.entry = self.STRUCTURE_TYPE.from_buffer(source, offset)

    @classmethod
    def iter_from_buffer(
        cls,
        source: ctypes.Array,
        expected_count: int | None = None,
        offset: int = 0,
        complete: bool = True,
    ) -> Generator[Self, None, None]:
        """Given a blob of memory, construct entries out of it.

        If `complete`, expect no bytes to be left over at all.
        """
        count = 0
        while offset < len(source) and (
            expected_count is None or count < expected_count
        ):
            entry = cls(source, offset)
            offset += entry.entry.entry_length
            yield entry
            count += 1
        if complete:
            assert offset == len(source)

        if expected_count is not None:
            assert count == expected_count

    def decode_by_offset(self, extra_offset: int, length: int) -> str | None:
        """Decode one of the dynamic fields."""
        if not length:
            return None

        start = self._offset + self.OFFSET_DYNAMIC + extra_offset
        raw = self._source[start : (start + length)]
        return raw.decode()

    @property
    def name(self) -> str | None:
        return self.decode_by_offset(0, self.entry.length_name)

    @property
    def type(self) -> str | None:
        return self.decode_by_offset(self.entry.length_name + 1, self.entry.length_type)

    @property
    def comment(self) -> str | None:
        return self.decode_by_offset(
            self.entry.length_name + 1 + self.entry.length_type + 1,
            self.entry.length_comment,
        )


class AdsSymbolEntry(EntryBase):
    STRUCTURE_TYPE = CAdsSymbolEntry
    OFFSET_DYNAMIC = CAdsSymbolEntry.length_comment.offset + 2


class DatatypeEntry(EntryBase):
    STRUCTURE_TYPE = CDatatypeEntry
    OFFSET_DYNAMIC = CDatatypeEntry.length_sub_items.offset + 2

    @property
    def array_dims(self) -> list[CDatatypeArrayInfo]:
        extra_offset = (
            +self.OFFSET_DYNAMIC
            + self.entry.length_name
            + 1
            + self.entry.length_type
            + 1
            + self.entry.length_comment
            + 1
        )
        return [
            CDatatypeArrayInfo.from_buffer(
                self._source,
                self._offset + extra_offset + i * ctypes.sizeof(CDatatypeArrayInfo),
            )
            for i in range(self.entry.length_array_dims)
        ]

    @property
    def sub_items(self) -> list[Self]:
        extra_offset = (
            +self.OFFSET_DYNAMIC
            + self.entry.length_name
            + 1
            + self.entry.length_type
            + 1
            + self.entry.length_comment
            + 1
            + self.entry.length_array_dims * ctypes.sizeof(CDatatypeArrayInfo)
        )
        return list(
            DatatypeEntry.iter_from_buffer(
                self._source,
                expected_count=self.entry.length_sub_items,
                offset=self._offset + extra_offset,
                complete=False,
            )
        )


def buffer_creator(size: int) -> Callable[[], type]:
    """Return a callable thing that will return in a ctypes-buffer."""
    return functools.partial(ctypes.create_string_buffer, size)
