FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
ARG SERVICE
COPY ${SERVICE} ./service
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
CMD ["python", "-m", "service.main"]
