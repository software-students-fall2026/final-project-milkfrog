FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["gunicorn", "-k", "gthread", "--threads", "4", "-w", "2", "--timeout", "120", "-b", "0.0.0.0:8000", "app:create_app()"]
