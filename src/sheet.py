from dataclasses import dataclass

from field import Field


@dataclass
class Sheet:
    """单个工作表的元数据。"""

    name: str               # 工作表名
    json_name: str          # 输出 json 文件名
    fields: list[Field]
