from dataclasses import dataclass

import pytest

from connecthub.warnings_utils import deprecated


def test_deprecated_emits_warning_via_decorator_on_function():
    deprecation_msg = "deprecation warning"

    @deprecated(deprecation_msg)
    def some_test_function_to_decorate():
        return 42

    # assert the functin still returns as expected but with expected deprecation warning
    with pytest.warns(DeprecationWarning, match=deprecation_msg):
        assert some_test_function_to_decorate() == 42


def test_deprecator_emits_warning_on_class():
    deprecation_msg = "deprecation warning"

    @deprecated(deprecation_msg)
    @dataclass
    class SomeTestClassToDecorate:
        foo: str = "foo"
        bar: str = "bar"

    with pytest.warns(DeprecationWarning, match=deprecation_msg):
        instantiated_class = SomeTestClassToDecorate()
        assert isinstance(instantiated_class, SomeTestClassToDecorate)
