FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir google-cloud-storage
WORKDIR /app
COPY *.py /app/
CMD ["python", "keys_worker.py"]
