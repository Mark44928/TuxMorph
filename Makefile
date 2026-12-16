.PHONY: check start

check:
	python3 -c "import py_compile; py_compile.compile('tuxmorph.py', doraise=True); print('cli: OK')"
	python3 -m unittest discover -s tests -t . -q && echo "tests: OK"
	python3 tuxmorph.py --once --no-color > /dev/null && echo "cli-run: OK"
	python3 tuxmorph.py --list-moods > /dev/null && echo "list-moods: OK"
	python3 tuxmorph.py --version > /dev/null && echo "version: OK"
	python3 -c "h=open('index.html').read(); assert '<title>' in h and 'TuxMorph' in h; print('check: OK')"

start:
	python3 -m http.server 8080