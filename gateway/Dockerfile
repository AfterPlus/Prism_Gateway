# Build from the REPO ROOT, because the image also needs data/ (seed files) from outside gateway/:
#     docker build -f gateway/Dockerfile -t prism-gateway .
FROM python:3.12-slim AS build
WORKDIR /w
COPY gateway/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
# Bake the embedding model into the image (step 7) so startup is offline-safe
ENV FASTEMBED_CACHE_PATH=/models
RUN PYTHONPATH=/install/lib/python3.12/site-packages python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')" \
 && chmod -R a+rX /models  # the app runs as an unprivileged user and must be able to read the model

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=build /models /models
# DATA_DIR tells app.config where the seed files are (outside a repo checkout there is no ../data)
ENV FASTEMBED_CACHE_PATH=/models DATA_DIR=/data PYTHONUNBUFFERED=1
COPY data /data
COPY gateway/ .
# run as an unprivileged user, not root
RUN useradd --system --no-create-home prism
USER prism
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
