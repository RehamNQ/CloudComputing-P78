FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/tasks.sqlite
RUN mkdir /data && chown 10001:10001 /data
COPY server.py ./
USER 10001:10001
EXPOSE 8080
CMD ["python", "server.py"]
