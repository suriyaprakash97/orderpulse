FROM python:3.12-slim
WORKDIR /app
COPY orderpulse/ orderpulse/
# Bind loopback by default. Run with host networking on Linux if needed;
# native local Python is the primary supported demo path.
CMD ["python", "-m", "orderpulse", "--db", "/app/data/orderpulse.sqlite", "--seed"]
