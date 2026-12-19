import httpx

from coliziune.ops.tunnel import SKIP_WARNING, check_health, ngrok_command, parse_logfmt, public_url

TUNNELS = {
    "tunnels": [
        {
            "public_url": "https://other.ngrok-free.app",
            "proto": "https",
            "config": {"addr": "http://localhost:9000"},
        },
        {
            "public_url": "http://demo.ngrok-free.app",
            "proto": "http",
            "config": {"addr": "http://localhost:8000"},
        },
        {
            "public_url": "https://demo.ngrok-free.app",
            "proto": "https",
            "config": {"addr": "http://localhost:8000"},
        },
    ],
    "uri": "/api/tunnels",
}


def test_the_command_logs_to_stdout_and_takes_a_static_domain():
    assert ngrok_command("ngrok", 8000) == [
        "ngrok",
        "http",
        "127.0.0.1:8000",
        "--log",
        "stdout",
        "--log-format",
        "logfmt",
    ]
    assert ngrok_command("ngrok", 8001, "demo.ngrok-free.app")[-2:] == [
        "--url",
        "https://demo.ngrok-free.app",
    ]
    assert ngrok_command("ngrok", 8000, "https://demo.ngrok-free.app")[-1] == "https://demo.ngrok-free.app"


def test_logfmt_lines_are_parsed_with_quoted_values():
    line = 't=2026-12-19T20:50:26+0200 lvl=info msg="starting web service" obj=web addr=127.0.0.1:4041'
    fields = parse_logfmt(line)
    assert fields["msg"] == "starting web service" and fields["addr"] == "127.0.0.1:4041"
    assert parse_logfmt('lvl=warn msg="unterminated') == {"lvl": "warn", "msg": '"unterminated'}
    assert parse_logfmt("") == {}


def test_the_https_tunnel_for_our_port_is_chosen():
    assert public_url(TUNNELS, 8000) == "https://demo.ngrok-free.app"
    assert public_url(TUNNELS, 8080) is None
    assert public_url({}, 8000) is None


def test_health_goes_through_the_tunnel_with_the_skip_header():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "ok"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert check_health("https://demo.ngrok-free.app/", client) == (200, '{"status":"ok"}')
    assert str(seen[0].url) == "https://demo.ngrok-free.app/api/v1/health"
    assert all(seen[0].headers[k] == v for k, v in SKIP_WARNING.items())


def test_an_ngrok_error_page_is_reported_as_not_the_api():
    page = httpx.Response(502, html="<html>offline</html>", headers={"ngrok-error-code": "ERR_NGROK_8012"})
    with httpx.Client(transport=httpx.MockTransport(lambda _: page)) as client:
        status, body = check_health("https://demo.ngrok-free.app", client)
    assert status == 502 and "ERR_NGROK_8012" in body


def test_no_answer_is_reported():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        assert check_health("https://demo.ngrok-free.app", client)[0] is None


def test_health_is_retried_until_the_api_answers():
    answers = iter(
        [httpx.Response(502, headers={"ngrok-error-code": "ERR_NGROK_8012"}), httpx.Response(200, json={})]
    )
    with httpx.Client(transport=httpx.MockTransport(lambda _: next(answers))) as client:
        assert check_health("https://demo.ngrok-free.app", client, attempts=3, delay=0) == (200, "{}")
