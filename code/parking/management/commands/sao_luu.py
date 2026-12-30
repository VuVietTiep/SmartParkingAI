import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Sao lưu cơ sở dữ liệu và ảnh vào một tệp zip (NF12)"

    def add_arguments(self, parser):
        parser.add_argument("--thu-muc", default=str(settings.BASE_DIR / "backup"))

    def handle(self, *args, **o):
        folder = Path(o["thu_muc"])
        folder.mkdir(parents=True, exist_ok=True)
        target, media = folder / f"saoluu-{timezone.localtime():%Y%m%d-%H%M%S}.zip", Path(settings.MEDIA_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "db.sqlite3"
            with closing(sqlite3.connect(settings.DATABASES["default"]["NAME"])) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(copy, "db.sqlite3")
                for p in media.rglob("*"):
                    if p.is_file():
                        z.write(p, Path("media") / p.relative_to(media))
        self.stdout.write(f"Đã lưu {target}")
