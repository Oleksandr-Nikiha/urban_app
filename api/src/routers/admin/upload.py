import io
import logging
import os
import uuid
from pathlib import Path

import aiofiles
import asyncpg
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

try:
    from PIL import Image, ImageOps

    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

from src.auth.deps import get_current_panel_staff

logger = logging.getLogger(__name__)

router = APIRouter()

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}  # HEIC браузери не показують
ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "application/octet-stream",
}
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB (Caddy пропускає до 16 MB на /admin/upload)


def _get_uploads_dir() -> Path:
    env_dir = os.environ.get("UPLOADS_DIR", "/app/uploads")
    path = Path(env_dir)
    if not path.is_dir():
        path = Path(__file__).resolve().parent.parent.parent.parent / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


@router.post("/upload")
async def upload_image(
    file: UploadFile = File(...),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """
    Завантажує зображення страви або банера безпосередньо з адмін-панелі.
    Зберігає локально у сховище та повертає публічний відносний URL (/api/uploads/...).
    """
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл не має назви",
        )

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Непідтримуваний формат файлу ({ext}). Дозволено: {allowed}",
        )

    if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Непідтримуваний MIME-тип ({file.content_type})",
        )

    # Читаємо вміст файлу та перевіряємо розмір
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Розмір файлу перевищує ліміт {MAX_FILE_SIZE // (1024 * 1024)} МБ",
        )

    uploads_dir = _get_uploads_dir()

    final_width: int | None = None
    final_height: int | None = None

    if not HAS_PILLOW:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Обробка зображень недоступна на сервері",
        )

    # Файл має бути справжнім зображенням: те, що Pillow не розпізнав, не зберігаємо
    # (інакше під розширенням .png можна покласти HTML/скрипт — polyglot-файл).
    try:
        img = Image.open(io.BytesIO(content))
        img.verify()
        img = Image.open(io.BytesIO(content))
    except Exception as exc:
        logger.warning("Відхилено завантаження: файл не є зображенням (%s)", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл пошкоджений або не є зображенням",
        ) from exc

    if ext == ".gif" and getattr(img, "is_animated", False):
        # Анімацію зберігаємо як є, але лише після перевірки, що це справжній GIF
        if img.format != "GIF":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Файл з розширенням .gif не є GIF-зображенням",
            )
        unique_name = f"{uuid.uuid4().hex[:16]}.gif"
        file_path = uploads_dir / unique_name
        async with aiofiles.open(file_path, "wb") as out_file:
            await out_file.write(content)
        saved_size = len(content)
        final_width, final_height = img.size
    else:
        # Стиснення та конвертація у WebP (до 1200x1200px Retina)
        try:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                img = img.convert("RGBA")
            else:
                img = img.convert("RGB")
            img.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            final_width, final_height = img.size
            out_buf = io.BytesIO()
            # method=6 забезпечує найвищу якість оптимізації алгоритму libwebp
            img.save(out_buf, format="WEBP", quality=84, method=6)
            optimized_bytes = out_buf.getvalue()
        except Exception as exc:
            logger.warning("Не вдалося конвертувати зображення у WebP: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Не вдалося обробити зображення. Спробуйте JPG або PNG.",
            ) from exc

        unique_name = f"{uuid.uuid4().hex[:16]}.webp"
        file_path = uploads_dir / unique_name
        async with aiofiles.open(file_path, "wb") as out_file:
            await out_file.write(optimized_bytes)
        saved_size = len(optimized_bytes)

    public_url = f"/api/uploads/{unique_name}"
    logger.info(
        "Адміністратор %s успішно завантажив зображення: %s (було: %d б, стало: %d б, %sx%s)",
        staff["full_name"],
        public_url,
        len(content),
        saved_size,
        final_width or "?",
        final_height or "?",
    )

    return {
        "url": public_url,
        "filename": unique_name,
        "size": saved_size,
        "original_size": len(content),
        "width": final_width,
        "height": final_height,
    }
