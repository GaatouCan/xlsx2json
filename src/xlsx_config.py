from dataclasses import dataclass

from sheet import Sheet


@dataclass
class XlsxConfig:
    """整个 xlsx 的元数据。"""

    directory: str          # 输出目录名
    class_name: str         # 生成的 LogicConfig 类名
    desc: str               # xlsx表格说明
    sheets: list[Sheet]
