FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Installed before the code is copied, so code changes reuse the cached layer.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py joblog.py scraper.py uploader.py ./

RUN useradd --create-home app && chown app /app
USER app

# Runs the job once and exits with its status code.
ENTRYPOINT ["python"]
CMD ["main.py"]
