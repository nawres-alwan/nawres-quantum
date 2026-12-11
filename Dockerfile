# Nawres Quantum web app (Render, Hugging Face Spaces, Railway, Fly.io… set PORT to change the port)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    PORT=7860

# Hugging Face Spaces run the container as user 1000
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir --no-deps . && chown -R user:user /home/user/app

USER user
EXPOSE 7860
CMD ["sh", "-c", "uvicorn nawres_quantum.app:app --host 0.0.0.0 --port ${PORT:-7860}"]
