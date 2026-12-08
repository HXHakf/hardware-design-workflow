"""从概念布局 JSON 生成可离线打开的 PCB 试排页面。"""

import argparse
import json
from pathlib import Path

from render_verifier import VERIFIER_TEMPLATE, inject, render, validate_project


PLANNER_TEMPLATE = VERIFIER_TEMPLATE.with_name("layout-planner.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="概念布局 JSON 路径")
    parser.add_argument("-o", "--output", type=Path, help="HTML 输出路径")
    parser.add_argument("--check", action="store_true", help="只校验项目数据")
    parser.add_argument("--template", type=Path, help="使用指定的 HTML 模板")
    parser.add_argument("--verifier", action="store_true", help="生成物理场验证器")
    parser.add_argument("--copper", type=Path, help="与 --verifier 一起使用的栅格化铜皮数据包")
    args = parser.parse_args()
    if args.copper and not args.verifier:
        parser.error("--copper 需要与 --verifier 一起使用")

    try:
        project = json.loads(args.project.read_text(encoding="utf-8"))
        if args.check:
            validate_project(project)
            print(f"校验通过: {project['name']}")
            return

        if args.verifier:
            copper = json.loads(args.copper.read_text(encoding="utf-8")) if args.copper else None
            html = render(project, copper, template=args.template or VERIFIER_TEMPLATE)
            suffix = "-verify.html"
        else:
            validate_project(project)
            template = args.template or PLANNER_TEMPLATE
            html = inject(template.read_text(encoding="utf-8"), project, "project-data")
            suffix = "-layout.html"

        output = args.output or args.project.with_name(args.project.stem + suffix)
        output.write_text(html, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"已生成 {output}")


if __name__ == "__main__":
    main()
