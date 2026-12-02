from exodus.proxy.anthropic_client import Upstream


def test_accept_encoding_from_client_is_not_forwarded():
    up = Upstream(base_url="https://api.example.com")
    req = up.build_request("POST", "/v1/messages",
                           {"accept-encoding": "br, zstd", "x-api-key": "k"}, b"{}", {})
    enc = req.headers.get("accept-encoding", "")
    assert "br" not in enc and "zstd" not in enc
    assert req.headers["x-api-key"] == "k"
