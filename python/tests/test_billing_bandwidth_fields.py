"""BillingDetails documents the bandwidth/requests sub-objects."""

from alterlab.client import BillingDetails


def test_docstring_documents_bandwidth_keys():
    doc = BillingDetails.__doc__ or ""
    for key in (
        "bandwidth",
        "proxy_bytes",
        "unit_bytes",
        "units",
        "extra_units",
        "pool",
    ):
        assert key in doc
    assert "requests" in doc and "byte_allowance_bytes" in doc


def test_dict_passthrough():
    payload = {"bandwidth": {"proxy_bytes": 10, "unit_bytes": 5, "units": 2}}
    billing = BillingDetails(payload)
    assert isinstance(billing, dict)
    assert billing["bandwidth"]["units"] == 2
