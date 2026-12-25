FROM --platform=linux/arm64 python:3.11-slim

WORKDIR /opt/j_project

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py api.py max.py service.py storage.py .

COPY . .

ENTRYPOINT ["python", "main.py"]

