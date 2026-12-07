FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
ENV PYTHONUNBUFFERED=1 TIKTOKEN_CACHE_DIR=/opt/tiktoken HF_HOME=/opt/hf
RUN pip install --no-cache-dir playwright==1.58.0 tiktoken tokenizers trafilatura markitdown requests google-cloud-bigquery google-cloud-storage
RUN python -c "import tiktoken; tiktoken.get_encoding('o200k_base')" && \
    python -c "from tokenizers import Tokenizer; Tokenizer.from_pretrained('Qwen/Qwen3-8B'); Tokenizer.from_pretrained('deepseek-ai/DeepSeek-V3')"
ENV HF_HUB_OFFLINE=1
WORKDIR /app
COPY crawl_worker.py /app/
CMD ["python", "crawl_worker.py"]
