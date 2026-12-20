# trk developer targets (venv uses python3 -m venv and pip; needs network once). `make test` needs only the system python3; fuzz and mutate use .venv (made by `make venv`).
PY ?= python3
VENV = .venv
VPY = $(VENV)/bin/python

.PHONY: test fuzz mutate ui-check ci demo run venv coverage badges

test:
	$(PY) -m unittest tests.test_agent_matrix tests.test_portable_workflows tests.test_session_usage tests.test_routing tests.test_sweep
	$(PY) -m unittest discover -s tests -p 'test_trk.py'
	$(PY) -m unittest discover -s tests -p 'test_mutation_kills.py'
	$(PY) -m unittest discover -s tests -p 'test_security.py'
	$(PY) -m unittest discover -s tests -p 'test_openspec.py'
	$(PY) -m unittest discover -s tests -p 'test_links.py'
	$(PY) -m unittest tests.test_work_brief tests.test_stages
	$(PY) -m unittest discover -s tests -p 'test_roa.py'
	$(PY) -m unittest discover -s tests -p 'test_setup.py'
	$(PY) -m unittest discover -s tests -p 'test_timeline.py'
	$(PY) -m unittest discover -s tests -p 'test_today_lint.py'
	$(PY) -m unittest discover -s tests -p 'test_replies.py'
	$(PY) -m unittest discover -s tests -p 'test_checks.py'
	$(PY) -m unittest discover -s tests -p 'test_portable.py'
	$(PY) -m unittest discover -s tests -p 'test_ready.py'
	$(PY) -m unittest discover -s tests -p 'test_queue.py'
	$(PY) -m unittest discover -s tests -p 'test_proof.py'
	$(PY) -m unittest discover -s tests -p 'test_due_group.py'
	$(PY) -m unittest discover -s tests -p 'test_ui_port.py'
	$(PY) -m unittest discover -s tests -p 'test_media.py'
	$(PY) -m unittest discover -s tests -p 'test_story.py'
	$(PY) -m unittest discover -s tests -p 'test_page_renews.py'
	$(PY) -m unittest discover -s tests -p 'test_facts.py'
	$(PY) -m unittest discover -s tests -p 'test_groups.py'
	$(PY) -m unittest discover -s tests -p 'test_search_question.py'
	$(PY) -m unittest discover -s tests -p 'test_history.py'
	$(PY) -m unittest discover -s tests -p 'test_play.py'

$(VPY):
	$(PY) -m venv $(VENV)
	$(VPY) -m pip install hypothesis mutmut pytest coverage

venv: $(VPY)

fuzz: $(VPY)
	$(VPY) -m unittest tests.test_fuzz tests.test_api_fuzz

mutate: $(VPY)
	rm -rf mutants
	env -u PYTHONDONTWRITEBYTECODE $(VENV)/bin/mutmut run
	$(VENV)/bin/mutmut results

ui-check:
	node trk/ui/contrast-check.mjs
	node trk/ui/token-audit.mjs
	node trk/ui/md-test.mjs
	node trk/ui/sinks-test.mjs
	node trk/ui/dates-test.mjs
	node trk/ui/timeline-test.mjs
	node trk/ui/story-test.mjs
	node trk/ui/renew-test.mjs
	node trk/ui/notes-test.mjs
	node trk/ui/notes-groups-test.mjs
	node trk/ui/notes-growth-test.mjs
	node trk/ui/fold-test.mjs
	node trk/ui/board.test.mjs
	node trk/ui/views.test.mjs
	node trk/ui/event.test.mjs
	node trk/ui/play-test.mjs

ci: test fuzz ui-check

demo:
	TRK_DB=./tracker.db ./bin/trk demo

run:
	TRK_DB=./tracker.db ./bin/trk ui --open

# Unit-test coverage of trk/ (coverage.py in the venv). Writes coverage.json for `make badges`.
coverage: $(VPY)
	$(VPY) -m coverage erase
	$(VPY) -m coverage run --source=trk -m unittest discover -s tests -p 'test_trk.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_mutation_kills.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_security.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_openspec.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_links.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_roa.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_setup.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_timeline.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_today_lint.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_replies.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_checks.py'
	$(VPY) -m coverage run --append --source=trk -m unittest discover -s tests -p 'test_portable.py'
	$(VPY) -m coverage report
	$(VPY) -m coverage json -o coverage.json -q

badges: coverage
	$(VPY) scripts/update_badges.py
