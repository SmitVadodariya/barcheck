# Contributing

Reproduce a problem with a minimal **synthetic** CSV and include the command and expected report code. Do not attach broker exports, private price data, or credentials. Run the tests with:

    python3 -m unittest discover -s tests -v

Keep price comparisons exact and avoid adding network access or dependencies without a concrete need. Include regression tests for format and output changes.
