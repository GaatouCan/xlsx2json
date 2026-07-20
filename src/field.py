from dataclasses import dataclass
from typing import Any


@dataclass
class Field:
    """单列字段的元数据。"""

    desc: Any
    name: str
    type: str
    target: Any
    modifier: str | None = None  # "index" / "key" / None

    @property
    def is_index(self) -> bool:
        return self.modifier == "index"

    @property
    def is_key(self) -> bool:
        return self.modifier == "key"

    @property
    def is_server(self) -> bool:
        """target 含 's' 表示该字段需下发到服务端。"""
        return isinstance(self.target, str) and "s" in self.target
