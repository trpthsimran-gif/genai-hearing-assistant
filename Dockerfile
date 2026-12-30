FROM python:3.13-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Do not run as root inside the container.
RUN useradd --create-home appuser
USER appuser
# APP_MODULE decides which of the two services this container becomes.
ENV APP_MODULE=app.api:app
CMD ["sh", "-c", "exec uvicorn $APP_MODULE --host 0.0.0.0 --port ${PORT:-8080}"]
