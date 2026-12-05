"""Runs the doctests of an opt-in list of pure modules in the unit job (#274).

Only modules that need no service, model, network or file system belong here; other ``>>>`` examples in the code are
illustrations and are not run. To add a module, see docs/testing/TEST_STRATEGY.md#doctests.
"""

import doctest
import importlib

import pytest

DOCTEST_MODULES = [
    "backend.datetime_utils",
    "backend.rag_pipeline.utils.text_cleaning",
    "backend.retrieval.domain.services",
]


@pytest.mark.parametrize("name", DOCTEST_MODULES)
def test_doctests(name):
    results = doctest.testmod(importlib.import_module(name), optionflags=doctest.NORMALIZE_WHITESPACE)

    assert results.attempted > 0, f"{name} is listed but has no doctests"
    assert results.failed == 0, f"doctest failures in {name}; see the captured output"
