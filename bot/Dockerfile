FROM python:3.12-slim

ENV MALLOC_ARENA_MAX=2

WORKDIR /app

RUN useradd -m appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src

USER appuser
CMD ["python", "-m", "src.main"]
