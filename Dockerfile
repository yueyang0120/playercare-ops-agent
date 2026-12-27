FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY pyproject.toml README.md ./
COPY playercare_agent ./playercare_agent

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

# Run as non-root user
RUN useradd --create-home appuser
USER appuser

EXPOSE 8080

CMD ["sh", "-c", "uvicorn playercare_agent.server:app --host 0.0.0.0 --port ${PORT}"]
