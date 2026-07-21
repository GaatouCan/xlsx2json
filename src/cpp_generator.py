import argparse
import os
import platform
import sys

from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from core import read_xlsx_metadata
from xlsx_config import XlsxConfig, XlsxSheet, XlsxField
from version import VERSION

# xlsx 字段类型 -> C++ 类型
_CPP_TYPE = {
    "int": "int",
    "float": "float",
    "string": "std::string",
    "object": "nlohmann::json",
    "item": "ItemConfigData",
    "itemlist": "ItemConfigList",
}

# 需要默认初始化为 0 的标量类型
_ZERO_INIT_TYPES = {"int", "float"}

# 索引最大层数（最多 3 维数组）
_MAX_INDEX_DEPTH = 3

_HEADER_TEMPLATE = "logic_config_header.h.j2"
_SOURCE_TEMPLATE = "logic_config_source.cpp.j2"


@dataclass
class SheetView:
    """整理后的单个 sheet 元数据，供模板直接取用。"""

    json_name: str
    pascal: str
    struct: str
    member: str
    fields: list[XlsxField]
    index_keys: list[XlsxField]  # 声明顺序的 index/key 字段（由外到内）
    container_type: str
    is_multi: bool


def _template_dir() -> Path:
    """模板目录；打包为单文件 exe 时模板被解包到 sys._MEIPASS 下。"""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir) / "templates"
    return Path(__file__).parent.parent / "templates"


_env = None


def _jinja_env() -> Environment:
    global _env
    if _env is None:
        _env = Environment(
            loader=FileSystemLoader(_template_dir()),
            extensions=["jinja2.ext.do"],
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )
        _env.globals.update(
            cpp_type=_cpp_type,
            base_name=_base_name,
            ref_name=_ref_name,
            zero_init_types=_ZERO_INIT_TYPES,
        )
    return _env


def _render(template_name: str, metadata: XlsxConfig) -> str:
    sheets = [_sheet_view(sheet) for sheet in metadata.sheets]

    return (
        _jinja_env()
        .get_template(template_name)
        .render(
            cls=metadata.class_name,
            directory=metadata.directory,
            desc=metadata.desc,
            sheets=sheets,
            # std::views::values 仅在存在 map 遍历时需要
            needs_ranges=any(
                sheet.is_multi and any(k.is_key for k in sheet.index_keys)
                for sheet in sheets
            ),

            python_version=platform.python_version(),
            script_version=VERSION,
        )
    )


def generate_logic_config_header(metadata: XlsxConfig) -> str:
    """根据表格元数据 生成读取表格的Logic_Config子类头文件"""
    return _render(_HEADER_TEMPLATE, metadata)


def generate_logic_config_implement(metadata: XlsxConfig) -> str:
    """根据表格元数据 生成读取表格的Logic_Config子类源文件"""
    return _render(_SOURCE_TEMPLATE, metadata)


def _cpp_type(field_type: str) -> str:
    return _CPP_TYPE[field_type]


def _base_name(name: str) -> str:
    """从 index/key 字段名推导可读的局部变量基名，去掉常见的 _idx/_index/_id 后缀。"""
    for suffix in ("_idx", "_index", "_id"):
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return name


def _ref_name(key: XlsxField) -> str:
    """以「该 key 所寻址的容器」命名局部变量：vector 用 _list，map 用 _map。"""
    suffix = "_list" if key.is_index else "_map"
    return _base_name(key.name) + suffix


def _sheet_view(sheet: XlsxSheet) -> SheetView:
    """整理单个 sheet 的元数据，便于生成代码使用。"""
    pascal = _pascal_case(sheet.json_name)
    struct = f"{pascal}Data"
    # 仅生成下发到服务端（target 含 's'）的字段
    fields = [field for field in sheet.fields if field.is_server]
    keys = [f for f in fields if f.is_index or f.is_key]
    is_multi = len(keys) > 0

    if len(keys) > _MAX_INDEX_DEPTH:
        raise ValueError(
            f"sheet[{sheet.name}] index/key 数量为 {len(keys)}，"
            f"最多支持 {_MAX_INDEX_DEPTH} 层索引"
        )

    member = f"{sheet.json_name}s_" if is_multi else f"{sheet.json_name}_"

    return SheetView(
        json_name=sheet.json_name,
        pascal=pascal,
        struct=struct,
        member=member,
        fields=fields,
        index_keys=keys,
        container_type=_container_type(keys, struct),
        is_multi=is_multi,
    )


def _container_type(keys: list, struct: str) -> str:
    """按 index/key 声明顺序从左到右（外到内）构造嵌套容器类型。"""
    if not keys:
        return struct

    head, *rest = keys
    inner = _container_type(rest, struct)
    if head.is_index:
        # index：连续下标，使用 vector
        return f"vector<{inner}>"
    # key：唯一但不连续，使用 flat_hash_map（键必为 int）
    return f"flat_hash_map<int, {inner}>"


def _pascal_case(name: str) -> str:
    return "".join(part.capitalize() for part in str(name).split("_"))


def generate_logic_config(src: str, dist: str):
    """读取 xlsx 元数据，生成 LogicConfig 子类的头文件与源文件。

    src 可以是单个 xlsx 文件，也可以是包含多个 xlsx 的目录。
    """
    assert src, "XLSX 输入路径错误"
    assert dist, "LogicConfig 输出路径错误"

    print(f"-- XLSX 输入路径: {os.getcwd()}\\{src}")
    print(f"-- LogicConfig 输出路径: {os.getcwd()}\\{dist}")

    xlsx_files = []

    if os.path.isfile(src):
        xlsx_files.append(src)
    else:
        for root, dirs, files in os.walk(src):
            for file in files:
                xlsx_files.append(os.path.join(root, file))

    dist_path = Path(dist)
    if not dist_path.exists():
        dist_path.mkdir(parents=True, exist_ok=True)
        print("-- 创建LogicConfig输出路径")

    count = 0
    # generated_files = []
    for xlsx_file in xlsx_files:
        xlsx_file = Path(xlsx_file)

        if not xlsx_file.name.endswith(".xlsx"):
            continue

        # 跳过 Excel 打开时生成的临时锁文件
        if xlsx_file.name.startswith("~$"):
            continue

        print(f"-- \tLoaded {xlsx_file}")
        metadata = read_xlsx_metadata(xlsx_file)
        cls = metadata.class_name

        header_file = dist_path / f"LogicConfig_{cls}.h"
        source_file = dist_path / f"LogicConfig_{cls}.cpp"
        header_file.write_text(generate_logic_config_header(metadata), encoding="utf-8")
        source_file.write_text(
            generate_logic_config_implement(metadata), encoding="utf-8"
        )

        # generated_files.append(str(header_file))
        # generated_files.append(str(source_file))
        print(f"-- \t已生成 {header_file}")
        print(f"-- \t已生成 {source_file}")

        count += 1

    print(f"-- {count} files has done")

    # return generated_files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="将xlsx配置表转换为json文件")
    parser.add_argument(
        "--input", type=Path, required=True, help="xlsx文件所在目录，或单个xlsx文件路径"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="输出的LogicConfig所在目录"
    )
    args = parser.parse_args()

    generate_logic_config(args.input, args.output)
