# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
#
# Linux runs Python and QML directly. macOS ships a self-contained app bundle.

VERSION := $(shell python3 -c 'import vpntray; print(vpntray.__version__)')
NAME    := vpn-tray-$(VERSION)

.PHONY: help test e2e lint install uninstall plasmoid dist macos clean

help:
	@echo "make test       unit tests (no root, no network)"
	@echo "make e2e        LIVE end-to-end test — really switches your VPNs (see README)"
	@echo "make lint       syntax checks for Python, shell and the applet metadata"
	@echo "make install    install for the current user (asks for sudo once)"
	@echo "make uninstall  remove everything (kill switch is turned off first)"
	@echo "make plasmoid   build dist/$(NAME).plasmoid (KDE Plasma 6 applet package)"
	@echo "make dist       build dist/$(NAME).tar.gz (Linux package and source)"
	@echo "make macos      build the macOS app and ZIP (requires macos/requirements-build.txt)"

test:
	python3 -m unittest discover -s tests -p 'test_*.py' -v

e2e:
	python3 tests/e2e_live.py

lint:
	python3 -m py_compile vpntray/*.py vpntray/backends/*.py tests/*.py
	for file in helper/vpn-tray-helper install.sh uninstall.sh macos/build.sh macos/privileged.sh macos/run-vpn; do bash -n "$$file" || exit; done
	python3 -c 'import json; json.load(open("plasmoid/metadata.json"))'

install:
	./install.sh

uninstall:
	./uninstall.sh

plasmoid:
	mkdir -p dist
	rm -f dist/$(NAME).plasmoid
	cd plasmoid && python3 -m zipfile -c ../dist/$(NAME).plasmoid metadata.json contents
	@echo "dist/$(NAME).plasmoid  (kpackagetool6 -t Plasma/Applet -i dist/$(NAME).plasmoid)"

dist:
	mkdir -p dist
	git archive --format=tar.gz --prefix=$(NAME)/ -o dist/$(NAME).tar.gz HEAD
	@echo "dist/$(NAME).tar.gz"

macos:
	./macos/build.sh

clean:
	rm -rf dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
