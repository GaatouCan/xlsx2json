import sys

from pathlib import Path
from jinja2 import Environment, FileSystemLoader, StrictUndefined

# 生成器版本
GENERATOR_VERSION = "0.1.0"

# 模板目录：PyInstaller 打包后模板被解包到 sys._MEIPASS（onefile 是临时目录，
# onedir 是 _internal/），未打包时则是项目根目录下的 templates/。
_bundle_dir = getattr(sys, "_MEIPASS", None)
TEMPLATE_DIR = (
    Path(_bundle_dir) / "templates" 
    if _bundle_dir 
    else Path(__file__).resolve().parent.parent / "templates"
)


# undefined=StrictUndefined：上下文里缺字段时直接报错，而不是静默渲染成空串——
# 生成器的输出没人逐行校对，静默出错代价太大。
# 不开 trim_blocks/lstrip_blocks：模板生成的是 C++ 代码，缩进与空行都有意义，
# 统一由模板里显式的 {%- -%} 控制，避免两套空白规则互相干扰。
TEMPLATE_ENV = Environment(
    loader                  = FileSystemLoader(str(TEMPLATE_DIR)),
    extensions              = ["jinja2.ext.do"],
    keep_trailing_newline   = True,
    undefined               = StrictUndefined,
)