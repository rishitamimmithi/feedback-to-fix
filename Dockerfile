FROM python:3.11-slim
WORKDIR /app
# CPU torch first: sentence-transformers would otherwise pull the ~2 GB CUDA build.
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Build both indexes and cache the embedding model inside the image, so containers start offline.
RUN python -m app.rag.index && python -m app.rag.index --context-headers
