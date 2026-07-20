import json
from pathlib import Path
from typing import Any

import pandas

from field import Field
from sheet import Sheet
from xlsx_config import XlsxConfig


VALID_TYPES = {"int", "string", "float", "object", "item", "itemlist"}
VALID_MODIFIERS = {"index", "key"}

# _parse_cell_value 返回该哨兵表示该字段为空、应被跳过（不写入 key）
_SKIP_FIELD = object()


def read_xlsx_metadata(xlsx_file_path: Path) -> XlsxConfig:
    """读取单个 xlsx 文件并解析为元数据。"""
    dfs = pandas.read_excel(xlsx_file_path, sheet_name=None, header=None)
    return parse_xlsx_metadata(dfs)


def parse_xlsx_metadata(sheets: dict[str, pandas.DataFrame]) -> XlsxConfig:
    """读取 xlsx 的 manifest 和各数据 sheet 字段元数据。"""
    sheet_items = list(sheets.items())
    manifest = _parse_manifest(sheet_items[0][1])

    return XlsxConfig(
        directory=manifest.get("Directory", ""),
        class_name=manifest.get("Class", ""),
        desc=manifest.get("Desc", ""),
        sheets=[
            _parse_sheet_metadata(sheet_name, df, manifest)
            for sheet_name, df in sheet_items[1:]
        ],
    )


def parse_item_token(token: str, path, sheet, idx, col):
    """将 'item_id:num' 解析为 {'item_id': int, 'num': int}"""
    parts = token.strip().split(":")
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ValueError(
            f"file[{path}] - sheet[{sheet}] - row[{idx}], column[{col}] "
            f"item 必须为 'item_id:num'，实际为 '{token}'"
        )
    try:
        return {"item_id": int(parts[0]), "num": int(parts[1])}
    except ValueError:
        raise ValueError(
            f"file[{path}] - sheet[{sheet}] - row[{idx}], column[{col}] "
            f"item_id 与 num 必须为整数，实际为 '{token}'"
        )


def export_xlsx_file(xlsx_file_path: str, output_dir: str) -> str:
    """将单个 xlsx 文件中的所有工作表合并导出为一个 JSON 文件，返回该文件路径。

    文件名取自配置表声明的目录名（如 appear），各工作表数据以其 json_name
    为键合并到同一对象中，例如 {"avatar": [...], "avatar_frame": [...]}。
    """
    if not xlsx_file_path:
        raise ValueError("XLSX 输入文件路径错误")
    if not output_dir:
        raise ValueError("JSON 输出路径错误")

    dfs = pandas.read_excel(xlsx_file_path, sheet_name=None, header=None)
    metadata = parse_xlsx_metadata(dfs)

    if not metadata.directory:
        raise RuntimeError(f"file{xlsx_file_path} 无法读取对应的生成JSON目录名")

    merged = {}
    for sheet in metadata.sheets:
        if sheet.name not in dfs:
            raise RuntimeError(f"file[{xlsx_file_path}] 找不到工作表 {sheet.name}")
        merged[sheet.json_name] = _parse_sheet_data(xlsx_file_path, sheet, dfs[sheet.name])

    json_file = Path(output_dir) / f"{metadata.directory}.json"
    json_file.parent.mkdir(parents=True, exist_ok=True)
    json_file.write_text(json.dumps(merged, indent=4, ensure_ascii=False), encoding="utf-8")

    return str(json_file)


def _parse_manifest(df) -> dict[str, Any]:
    if df.shape[0] == 0:
        return {}

    keys = df.iloc[0]
    values = df.iloc[1] if df.shape[0] > 1 else []
    manifest = {}

    for col_index, key in keys.items():
        if pandas.isna(key):
            continue

        value = values.iloc[col_index] if col_index < len(values) else None
        manifest[str(key)] = _json_value(value)

    return manifest


def _parse_sheet_metadata(sheet_name: str, df, manifest: dict[str, Any]) -> Sheet:
    fields = []

    for col_index in range(df.shape[1]):
        desc = _cell(df, 0, col_index)
        name = _cell(df, 1, col_index)
        field_type = _cell(df, 2, col_index)
        target = _cell(df, 3, col_index)

        if name is None:
            break

        base_type, modifier = _parse_field_type(field_type, sheet_name, col_index)

        fields.append(
            Field(desc=desc, name=name, type=base_type, target=target, modifier=modifier)
        )

    return Sheet(name=sheet_name, json_name=manifest.get(sheet_name), fields=fields)


def _parse_field_type(field_type, sheet_name: str, col_index: int) -> tuple[str, str | None]:
    """解析字段类型，支持 'int;index'、'int;key' 形式，返回 (基础类型, 修饰符)。"""
    parts = [part.strip() for part in str(field_type).split(";")]
    base_type = parts[0]
    modifier = parts[1] if len(parts) > 1 else None

    if base_type not in VALID_TYPES:
        raise ValueError(
            f"sheet[{sheet_name}], column[{col_index}] "
            f"未知类型 '{field_type}'，仅支持 {sorted(VALID_TYPES)}"
        )

    if modifier is not None and modifier not in VALID_MODIFIERS:
        raise ValueError(
            f"sheet[{sheet_name}], column[{col_index}] "
            f"未知修饰符 '{modifier}'，仅支持 {sorted(VALID_MODIFIERS)}"
        )

    # index/key 用作数组下标或 map 键，只能修饰 int 类型
    if modifier in VALID_MODIFIERS and base_type != "int":
        raise ValueError(
            f"sheet[{sheet_name}], column[{col_index}] "
            f"修饰符 '{modifier}' 只能用于 int 类型，实际类型为 '{base_type}'"
        )

    return base_type, modifier


def _parse_sheet_data(
    path: str,
    sheet: Sheet,
    df,
) -> list[dict[str, Any]]:
    sheet_name = sheet.name
    sheet_data = []

    columns = [
        (col_index, field)
        for col_index, field in enumerate(sheet.fields)
        if field.is_server
    ]

    for idx, row in df.iterrows():
        # 从实际第5行开始读数据
        if idx <= 3:
            continue

        # 读到首列数据为空的行停止读取当前工作表
        if pandas.isna(row.iloc[0]):
            break

        item = {}
        for col_index, col in columns:
            value = row.iloc[col_index]

            if pandas.isna(value):
                continue

            parsed = _parse_cell_value(value, col, path, sheet_name, idx)
            if parsed is _SKIP_FIELD:
                continue

            item[col.name] = parsed

        sheet_data.append(item)

    return sheet_data


def _parse_cell_value(value, col: Field, path: str, sheet_name: str, idx: int):
    col_name = col.name
    col_type = col.type

    # string / item / itemlist 允许 cell 为空，留空时跳过该字段
    if col_type in ("string", "item", "itemlist") and _is_empty(value):
        return _SKIP_FIELD

    if col_type == "object":
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, (dict, list)):
                    return parsed
                raise ValueError(
                    f"file[{path}] - sheet[{sheet_name}] - row[{idx}], "
                    f"column[{col_name}] is not an object or array"
                )
            except json.JSONDecodeError:
                raise ValueError(
                    f"file[{path}] - sheet[{sheet_name}] - row[{idx}], "
                    f"column[{col_name}] failed to parse to json"
                )
        raise TypeError(
            f"file[{path}] - sheet[{sheet_name}] - row[{idx}], "
            f"column[{col_name}] expect string"
        )

    if col_type in ("item", "itemlist"):
        if not isinstance(value, str):
            raise TypeError(
                f"file[{path}] - sheet[{sheet_name}] - row[{idx}], "
                f"column[{col_name}] expect string"
            )
        if col_type == "item":
            return parse_item_token(value, path, sheet_name, idx, col_name)
        return [
            parse_item_token(token, path, sheet_name, idx, col_name)
            for token in value.split("|")
        ]

    return value


def _cell(df, row_index: int, col_index: int):
    if row_index >= df.shape[0] or col_index >= df.shape[1]:
        return None

    return _json_value(df.iat[row_index, col_index])


def _is_empty(value) -> bool:
    """判断 cell 是否为空：NaN 或空白字符串均视为空。"""
    return pandas.isna(value) or (isinstance(value, str) and value.strip() == "")


def _json_value(value):
    if pandas.isna(value):
        return None
    return value
