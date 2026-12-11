FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py openapi.json .

EXPOSE 8000


# securilog-ml-historique-asset-v1
COPY ml_historique.json ./ml_historique.json

# securilog-ml-periode-assets-v1
COPY securilog_ml_periode.py ml_reference.json ml_modele.joblib ./
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "app:app"]

# securilog-ml-espace-assets-v1
COPY securilog_ml_espace.py ml_espace.html ./
COPY ml_comparaison.html ./

COPY securilog_ml_logs.py ./

