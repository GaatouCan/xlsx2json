from dataclasses import dataclass
from typing import Any

@dataclass
class XlsxField:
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

@dataclass
class XlsxSheet:
    """单个工作表的元数据。"""

    name: str               # 工作表名
    json_name: str          # 输出 json 文件名
    fields: list[XlsxField]


@dataclass
class XlsxConfig:
    """整个 xlsx 的元数据。"""

    directory: str          # 输出目录名
    class_name: str         # 生成的 LogicConfig 类名
    desc: str               # xlsx表格说明
    sheets: list[XlsxSheet]
