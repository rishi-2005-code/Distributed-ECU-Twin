CXX ?= c++
CXXFLAGS ?= -std=c++11 -O2 -Wall -Wextra -Werror -pedantic
INCLUDE = -Ifirmware/include
HEADERS = $(wildcard firmware/include/*.hpp)
PYTHON ?= python3
.PHONY: all test train demo report firmware clean
all: build/sim build/core_test build/firmware_loop
build/%: firmware/native/%.cpp $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) $< -o $@
test: all
	./build/core_test
	$(PYTHON) -m unittest discover -s tests -v
train: build/sim
	$(PYTHON) -m lab train
demo: build/sim
	$(PYTHON) -m lab serve
report: build/sim
	$(PYTHON) -m lab evaluate
firmware:
	pio run
clean:
	rm -rf build

.PHONY: offline
offline: build/sim
	$(PYTHON) -m lab.offline

build/firmware_loop: tests/firmware_loop.cpp tests/stubs/Arduino.h tests/stubs/driver/twai.h firmware/src/main.cpp $(HEADERS)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $(INCLUDE) -Itests/stubs $< -o $@
