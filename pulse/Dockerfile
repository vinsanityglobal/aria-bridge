FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py demo.py ./
CMD ["sh", "-c", "python demo.py --seed && exec python server.py"]
