FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir confluent-kafka==2.8.0
COPY producteur.py /app/producteur.py
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/app/producteur.py"]
CMD ["run"]
