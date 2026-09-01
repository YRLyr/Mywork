"""Mywork 项目的最小结构测试。"""

from pathlib import Path


REQUIRED_FILES = ("README.md", "requirements.txt", ".gitignore", "test1.py")


def test_project_structure() -> list[str]:
    """确认实验项目的四个基础文件均已创建。"""
    project_root = Path(__file__).resolve().parent
    missing = [name for name in REQUIRED_FILES if not (project_root / name).is_file()]
    assert not missing, f"缺少项目文件: {', '.join(missing)}"
    return list(REQUIRED_FILES)


if __name__ == "__main__":
    checked_files = test_project_structure()
    print("Mywork 项目结构测试: PASS")
    print("已检查文件:", ", ".join(checked_files))
