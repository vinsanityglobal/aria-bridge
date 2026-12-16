FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aess.html storefront.py monitor.py seller.py catalog.json ./
ENV HOST=0.0.0.0 PORT=8080 PULSE_DB=/data/pulse.sqlite3
CMD ["python", "seller.py"]
