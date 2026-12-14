import pytest


@pytest.mark.parametrize(
    "op,p,code",
    [
        ("bad", {}, "NOT_FOUND"),
        ("", {}, "INVALID"),
        ("engine.info", [], "INVALID"),
        ("engine.info", {"timeout_s": False}, "INVALID"),
        ("engine.info", {"bad": {2}}, "INVALID"),
    ],
)
def test_boundary(api, op, p, code):
    assert api(op, p, False)["code"] == code


def test_cancel(api):
    assert api("engine.info", {}, False, cancelled=lambda: True)["code"] == "CANCELLED"
