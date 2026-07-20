import argparse
import os

from pathlib import Path
from core import export_xlsx_file

def xlsx_to_json(src: str, dist: str):
    """将xlsx配置表转换为json文件"""

    assert src, 'XLSX 输入路径错误'
    assert dist, 'JSON 输出路径错误'

    print(f'-- XLSX 输入路径: {os.getcwd()}\\{src}')
    print(f'-- JSON 输出路径: {os.getcwd()}\\{dist}')

    if not os.path.exists(dist):
        os.makedirs(dist)
        print('-- 创建JSON输出路径')

    count = 0

    # 收集待处理的xlsx文件
    xlsx_files = []

    if os.path.isfile(src):
        # 指定的是单个xlsx文件，只处理该文件
        xlsx_files.append(src)
    else:
        # 指定的是文件夹，遍历所有xlsx文件
        for root, dirs, files in os.walk(src):
            for file in files:
                xlsx_files.append(os.path.join(root, file))

    for path in xlsx_files:
        file = os.path.basename(path)

        if not file.endswith('.xlsx'):
            continue

        # 临时文件跳过
        if file.startswith('~'):
            continue

        print(f'-- \tLoaded {path}')
        json_file = export_xlsx_file(path, dist)
        print(f'-- \t已生成 {json_file}')

        count += 1

    print(f'-- {count} files has done')

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="将xlsx配置表转换为json文件")
    parser.add_argument("--input", type=Path, required=True, help="xlsx文件所在目录，或单个xlsx文件路径")
    parser.add_argument("--output", type=Path, required=True, help="输出的json所在目录")
    args = parser.parse_args()

    xlsx_to_json(args.input, args.output)
