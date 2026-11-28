import logging
import os
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand

logger = logging.getLogger("peiligo.events")


class Command(BaseCommand):
    help = "周期处理公开页面到期（--once 只执行一个周期）。"

    def add_arguments(self, parser):
        parser.add_argument(
            "--interval",
            type=int,
            default=int(os.environ.get("SCHED_INTERVAL_SECONDS", "30")),
            help="两个运行周期之间的间隔秒数（缺省 30，或 SCHED_INTERVAL_SECONDS）。",
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="只执行一个周期后退出（手工补跑与测试）。",
        )

    def _cycle(self):
        """单周期：失败记结构化日志但不抛出（周期循环不因单次失败终止）。"""
        try:
            call_command("expire_pages", stdout=self.stdout)
        except Exception:
            logger.exception(
                "页面到期处理周期失败",
                extra={"event": "expire_pages.scheduler_error"},
            )
            self.stderr.write("页面到期处理失败（详见结构化日志），将在下周期重试")

    def handle(self, *args, **options):
        interval = max(int(options["interval"]), 1)
        self._cycle()
        if options["once"]:
            return
        while True:
            time.sleep(interval)
            self._cycle()
