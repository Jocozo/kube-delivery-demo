FROM python:3.12-slim
WORKDIR /app
COPY app.py dashboard.html ./
USER 10001:10001
EXPOSE 8080
CMD ["python", "-u", "-B", "app.py"]
