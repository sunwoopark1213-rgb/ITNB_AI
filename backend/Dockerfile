FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements.lock* ./
RUN if [ -s requirements.lock ]; then \
      pip install --no-cache-dir -r requirements.txt -c requirements.lock; \
    else pip install --no-cache-dir -r requirements.txt; fi
COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]