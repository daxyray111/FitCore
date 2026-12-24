FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "psycopg[binary]==3.2.*"
COPY server.py .
COPY static ./static
ENV PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
