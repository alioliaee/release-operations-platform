import unittest

from components.configuration_management.servicestore import (
    ConfigurationAuthError,
    ConfigurationProtocolError,
    ServiceStoreClient,
    ServiceStoreSettings,
    compute_diff,
    flatten_json,
)


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self.response

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.response


def settings():
    return ServiceStoreSettings(
        base_url="https://config.example.local/api",
        environments={"prod": 2, "staging": 1},
        platforms=("ios", "android"),
    )


class ServiceStoreClientTests(unittest.TestCase):
    def test_fetch_configuration(self):
        session = FakeSession(FakeResponse(payload={"value": {"feature": True}}))
        client = ServiceStoreClient(settings(), session=session)

        result = client.fetch_configuration(
            platform="ios",
            environment="prod",
            token="secret-token",
        )

        self.assertEqual({"feature": True}, result)
        method, url, kwargs = session.calls[0]
        self.assertEqual("GET", method)
        self.assertTrue(url.endswith("/iosConfiguration/get"))
        self.assertEqual({"Environment": 2}, kwargs["params"])
        self.assertEqual("secret-token", kwargs["headers"]["Authorization"])
        self.assertEqual(30.0, kwargs["timeout"])

    def test_set_configuration(self):
        session = FakeSession(FakeResponse(status_code=204, payload=None))
        client = ServiceStoreClient(settings(), session=session)

        client.set_configuration(
            platform="android",
            environment="staging",
            token="token",
            config={"x": 1},
        )

        method, url, kwargs = session.calls[0]
        self.assertEqual("POST", method)
        self.assertTrue(url.endswith("/androidConfiguration/set"))
        self.assertEqual(
            {"environment": 1, "config": {"x": 1}},
            kwargs["json"],
        )

    def test_auth_error(self):
        client = ServiceStoreClient(
            settings(),
            session=FakeSession(FakeResponse(status_code=401, payload={})),
        )
        with self.assertRaises(ConfigurationAuthError):
            client.fetch_configuration(
                platform="ios",
                environment="prod",
                token="bad",
            )

    def test_invalid_contract_is_protocol_error(self):
        client = ServiceStoreClient(
            settings(),
            session=FakeSession(FakeResponse(payload={"value": []})),
        )
        with self.assertRaises(ConfigurationProtocolError):
            client.fetch_configuration(
                platform="ios",
                environment="prod",
                token="token",
            )


class DiffTests(unittest.TestCase):
    def test_flatten_json_supports_lists(self):
        self.assertEqual(
            {
                "a.b[0]": 1,
                "a.b[1].c": 2,
            },
            flatten_json({"a": {"b": [1, {"c": 2}]}}),
        )

    def test_compute_diff(self):
        diff = compute_diff(
            {"a": 1, "nested": {"x": 2}, "items": [1, 2]},
            {"a": 3, "nested": {"y": 4}, "items": [1, 2, 5]},
        )

        self.assertEqual(frozenset({"nested.y", "items[2]"}), diff.added)
        self.assertEqual(frozenset({"nested.x"}), diff.removed)
        self.assertEqual(frozenset({"a"}), diff.modified)
        self.assertTrue(diff.has_changes)


if __name__ == "__main__":
    unittest.main()
