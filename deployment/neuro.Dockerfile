FROM gcc:14-bookworm AS build
WORKDIR /src
COPY Makefile .
COPY firmware/ firmware/
RUN make CXX="g++ -static-libstdc++ -static-libgcc" build/line build/neuro build/sim

FROM python:3.12-slim-bookworm
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt "fastapi>=0.115,<1" "pydantic>=2.7,<3" "uvicorn>=0.30,<1"
COPY --from=build /src/build/ build/
COPY lab/ lab/
COPY research/plant-model.json research/
COPY deployment/neuro_worker.py deployment/
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","uvicorn","deployment.neuro_worker:app","--host","0.0.0.0","--port","8080","--no-access-log"]
