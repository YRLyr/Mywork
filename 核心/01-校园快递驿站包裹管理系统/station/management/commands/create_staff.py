"""Create a local staff account without a shared password or command-line secret."""
import getpass
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "创建本地工作人员账号；密码交互隐藏输入，或由指定环境变量读取。"

    def add_arguments(self, parser):
        parser.add_argument("username", help="登录账号，不超过50个字符")
        parser.add_argument("--reset-password", action="store_true", help="为已存在的账号重设密码并启用工作人员权限")
        parser.add_argument("--password-env", help="可选：读取此环境变量的密码，适用于自动化初始化")
        parser.add_argument("--local-demo", action="store_true", help="仅在本机演示配置中允许简短演示密码")

    def handle(self, *args, **options):
        if options["local_demo"] and not getattr(settings, "LOCAL_DEMO_MODE", False):
            raise CommandError("演示密码仅限 courier_web.local_settings 或 courier_web.demo_settings 配置。")
        User = get_user_model()
        username = options["username"].strip()
        if not username or len(username) > 50:
            raise CommandError("账号不能为空，且不能超过50个字符。")
        try:
            User._meta.get_field("username").run_validators(username)
        except ValidationError as exc:
            raise CommandError("；".join(exc.messages)) from exc

        existing = User.objects.filter(username=username).first()
        if existing and not options["reset_password"]:
            self.stdout.write("账号已存在；若需重设密码，请添加 --reset-password。")
            return
        password_env = options.get("password_env")
        if password_env:
            password = os.environ.get(password_env)
            if not password:
                raise CommandError("指定环境变量不存在或为空。")
        else:
            try:
                password = getpass.getpass("设置密码（输入不显示）：")
                repeated = getpass.getpass("再次输入密码：")
            except (EOFError, KeyboardInterrupt) as exc:
                raise CommandError("密码输入已取消。") from exc
            if password != repeated:
                raise CommandError("两次输入的密码不一致。")

        user = existing or User(username=username)
        if not password:
            raise CommandError("密码不能为空。")
        if not options["local_demo"]:
            try:
                validate_password(password, user)
            except ValidationError as exc:
                raise CommandError("；".join(exc.messages)) from exc
        user.is_active = True
        user.is_staff = True
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS("工作人员账号已保存。"))
