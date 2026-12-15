FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd --no-create-home appuser
USER appuser
# Sin registro de accesos: la URL del webhook lleva un secreto.
CMD ["sh", "-c", "uvicorn app.main:crear --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
