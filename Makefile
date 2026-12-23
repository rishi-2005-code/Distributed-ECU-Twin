export ORT_DISABLE_TELEMETRY := 1
CXX ?= c++
CXXFLAGS ?= -std=c++11 -O2 -Wall -Wextra -Werror -pedantic
INCLUDE = -Ifirmware/include
HEADERS = $(wildcard firmware/include/*.hpp)
PYTHON ?= python3
.PHONY: all test train demo report firmware clean
all: build/water_capture build/neuro build/line_loop build/current_net build/line build/rtu_test build/recorder_test build/meter build/endurance build/sim build/core_test build/firmware_loop build/edge_test
build/%: firmware/native/%.cpp $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) $< -o $@
test: all
	./build/rtu_test > build/reference-rtu.hex
	./build/recorder_test
	./build/core_test
	./build/edge_test
	./build/meter
	$(PYTHON) -m unittest discover -s tests -v
train: build/sim
	$(PYTHON) -m lab train
demo: build/sim build/line build/line_loop build/neuro
	$(PYTHON) -m lab serve
report: build/sim
	$(PYTHON) -m lab evaluate
firmware:
	pio run
clean:
	rm -rf build

.PHONY: offline
offline: build/sim build/line build/line_loop build/neuro
	$(PYTHON) -m lab.offline

build/firmware_loop: tests/firmware_loop.cpp tests/stubs/Arduino.h tests/stubs/driver/twai.h firmware/src/main.cpp $(wildcard firmware/src/*.hpp) $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) -Itests/stubs $< -o $@

.PHONY: campaign endurance
campaign: build/firmware_loop
	$(PYTHON) -m lab campaign
endurance: build/endurance
	$(PYTHON) -m lab endurance --hours 24

.PHONY: pcb
pcb:
	mkdir -p build/fab
	kicad-cli pcb drc --exit-code-violations -o build/hub.rpt hardware/hub/hub.kicad_pcb
	kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts -o build/fab/ hardware/hub/hub.kicad_pcb
	kicad-cli pcb export drill -o build/fab/ hardware/hub/hub.kicad_pcb
	openscad -o build/fab/tray.stl hardware/hub/tray.scad

build/meter: tests/meter.cpp tests/stubs/Arduino.h tests/stubs/Wire.h firmware/src/sensors.hpp $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) -Itests/stubs $< -o $@

.PHONY: bench-cad
bench-cad:
	mkdir -p build/bench/pcb
	kicad-cli pcb drc --exit-code-violations -o build/bench/pcb/drc.rpt hardware/bench/sensor-link.kicad_pcb
	kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts -o build/bench/pcb/ hardware/bench/sensor-link.kicad_pcb
	kicad-cli pcb export drill -o build/bench/pcb/ hardware/bench/sensor-link.kicad_pcb
	openscad -o build/bench/base.dxf -D 'part="drill"' hardware/bench/bench.scad
	for part in base riser cover; do openscad --export-format binstl -o build/bench/$$part.stl -D "part=\"$$part\"" hardware/bench/bench.scad || exit 1; done
	$(PYTHON) tools/check_bench_cad.py

build/line_loop: tests/line_loop.cpp tests/stubs/Arduino.h firmware/src/main.cpp firmware/src/line_node.hpp $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) -Itests/stubs $< -o $@

build/line build/neuro: firmware/native/line_model.hpp

.PHONY: gateway-cad
gateway-cad:
	mkdir -p build/gateway/board
	kicad-cli pcb drc --exit-code-violations -o build/gateway/drc.rpt hardware/gateway/gateway.kicad_pcb
	kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts -o build/gateway/board/ hardware/gateway/gateway.kicad_pcb
	kicad-cli pcb export drill -o build/gateway/board/ hardware/gateway/gateway.kicad_pcb
	for part in base lid; do openscad --export-format binstl -o build/gateway/$$part.stl -D "part=\"$$part\"" hardware/gateway/enclosure.scad || exit 1; done
	$(PYTHON) tools/check_gateway_cad.py

.PHONY: water-cad
water-cad:
	mkdir -p build/water/fab
	kicad-cli pcb drc --exit-code-violations -o build/water/drc.txt hardware/pump/carrier.kicad_pcb
	kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts -o build/water/fab/ hardware/pump/carrier.kicad_pcb
	kicad-cli pcb export drill -o build/water/fab/ hardware/pump/carrier.kicad_pcb
	$(PYTHON) -m zipfile -c build/water/carrier-review.zip build/water/fab

.PHONY: water-review
water-review: water-cad
	kicad-cli pcb export step --board-only --force -o build/water/carrier.step hardware/pump/carrier.kicad_pcb
	kicad-cli pcb export pos --format csv --units mm --side front -o build/water/placement.csv hardware/pump/carrier.kicad_pcb
	openscad -o build/water/plate.stl hardware/pump/plate.scad
	$(PYTHON) tools/water_pack.py
