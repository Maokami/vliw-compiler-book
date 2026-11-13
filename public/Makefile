.PHONY: check test exercises demos

check:
	python3 tools/check_course.py

test:
	python3 -m unittest discover -s tests -v

exercises:
	python3 -m exercises.check --reference

demos:
	python3 tools/experiments.py
