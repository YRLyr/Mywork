#!/usr/bin/env python
"""Django command entry for the courier station demo system."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "courier_web.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
