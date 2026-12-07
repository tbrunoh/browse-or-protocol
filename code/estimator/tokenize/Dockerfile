FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TIKTOKEN_CACHE_DIR=/opt/tiktoken HF_HOME=/opt/hf
RUN pip install --no-cache-dir tiktoken tokenizers lxml lxml_html_clean trafilatura google-cloud-bigquery google-cloud-storage
RUN python -c "import tiktoken; tiktoken.get_encoding('o200k_base')" && \
    python -c "from tokenizers import Tokenizer; Tokenizer.from_pretrained('deepseek-ai/DeepSeek-V3')"
WORKDIR /app
COPY src/ /app/src/
ENV HF_HUB_OFFLINE=1
CMD ["python", "src/tokenize_worker.py"]
