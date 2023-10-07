FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY station-sim/ .
EXPOSE 8080 8081 8083 8084 9000 9001 9002
CMD ["python3", "app.py"]
