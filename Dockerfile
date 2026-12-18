FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1
ENV APP_HOST=0.0.0.0
ENV API_HOST=0.0.0.0

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 7860 8000
CMD ["sh", "-c", "python 服务/api.py & python app.py"]
