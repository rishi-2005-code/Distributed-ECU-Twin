FROM gcc:14-bookworm AS compiler
WORKDIR /src
COPY firmware/ firmware/
RUN g++ -O2 -std=c++11 -Ifirmware/include firmware/native/sim.cpp -o /sim
FROM python:3.12-slim-bookworm
WORKDIR /opt/twin
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt requirements-bridge.txt ./
RUN python -m pip install --no-cache-dir -r requirements-bridge.txt
COPY --from=compiler /sim build/sim
COPY lab/ lab/
USER 10001:10001
ENTRYPOINT ["python","-m","lab","bridge"]
CMD ["--case","drag","--influx"]
