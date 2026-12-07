from dataclasses import dataclass
from typing import ClassVar

import pyads


@dataclass
class AdsSettings:
    """Wrapper for ADS connection settings.

    This also centralizes default settings and implicitly derived settings.
    """

    host: str | None = None
    ams_id: str | None = None
    port: int | None = None

    DEFAULT_HOST: ClassVar[str] = "127.0.0.1"
    DEFAULT_NET_ID: ClassVar[str] = "127.0.0.1.1.1"
    DEFAULT_PORT: ClassVar[int] = pyads.PORT_TC3PLC1

    @property
    def host_or_default(self) -> str:
        return self.host or self.host_default

    @property
    def ams_id_or_default(self) -> str:
        return self.ams_id or self.ams_id_default

    @property
    def port_or_default(self) -> int:
        return self.port or self.DEFAULT_PORT

    @property
    def host_default(self) -> str:
        if self.ams_id is not None:
            groups = self.ams_id.split(".")
            if len(groups) == 6 and all(groups):
                return ".".join(groups[:4])

        return self.DEFAULT_HOST

    @property
    def ams_id_default(self) -> str:
        if self.host is not None:
            groups = self.host.split(".")
            if len(groups) == 4 and all(groups):
                return self.host + ".1.1"

        return self.DEFAULT_NET_ID
