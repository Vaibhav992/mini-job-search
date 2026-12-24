FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

RUN printf 'label ::1/128 0\nlabel ::/0 1\nlabel 2002::/16 2\nlabel ::/96 3\nlabel ::ffff:0:0/96 4\n' > /etc/gai.conf

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home matcher && chown matcher /srv
USER matcher

COPY app/__init__.py app/config.py app/db.py app/embeddings.py app/
RUN python -c "from app.embeddings import embed; embed(['warm up'])"

COPY .streamlit .streamlit
COPY data data
COPY app app
COPY ui.py .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
