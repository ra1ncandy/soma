.PHONY: build test bench vet shadow clean

BINARY := bin/soma
BRIDGE_BINARY := bin/soma-bridge-discord

VERSION ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo dev)
COMMIT  ?= $(shell git rev-parse --short=12 HEAD 2>/dev/null || echo unknown)
DATE    ?= $(shell date -u +%Y-%m-%dT%H:%M:%SZ)
PKG := github.com/ra1ncandy/soma
LDFLAGS := -s -w \
	-X $(PKG)/internal/cli.buildVersion=$(VERSION) \
	-X $(PKG)/internal/cli.buildCommit=$(COMMIT) \
	-X $(PKG)/internal/cli.buildDate=$(DATE)
BRIDGE_LDFLAGS := -s -w -X main.version=$(VERSION)

build:
	CGO_ENABLED=0 go build -trimpath -ldflags="$(LDFLAGS)" -o $(BINARY) ./cmd/soma
	CGO_ENABLED=0 go build -trimpath -ldflags="$(BRIDGE_LDFLAGS)" -o $(BRIDGE_BINARY) ./cmd/soma-bridge-discord

test:
	go test -race -v ./...

bench:
	go test -race -v ./benchmarks/...

vet:
	go vet ./...

shadow: build
	TMP=$$(mktemp -d) && trap 'rm -rf "$$TMP"' EXIT && ./$(BINARY) shadow run --dir "$$TMP" --out-md docs/benchmarks/BENCHMARK_REPORT.md

clean:
	rm -rf bin/ coverage.out
