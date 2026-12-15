PYTHON ?= .venv-ndl/bin/python

.PHONY: test check check-env

test:
	$(PYTHON) -m unittest discover -s tests -v

check: test
	@for f in bin/*.sh bin/study/*.sh; do sh -n "$$f" || exit; done
	shellcheck -S warning bin/*.sh bin/study/*.sh
	$(PYTHON) -c 'import ast, pathlib; [ast.parse(p.read_text(), filename=str(p)) for p in pathlib.Path("bin").rglob("*.py")]'

check-env:
	$(PYTHON) bin/check-env.py --cuda
