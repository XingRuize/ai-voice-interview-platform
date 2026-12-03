import sys
import types


def install_requests_stub():
    try:
        import requests  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    module = types.ModuleType("requests")

    class RequestException(Exception):
        pass

    def unavailable(*args, **kwargs):
        raise RequestException("requests is not installed in the test interpreter")

    module.RequestException = RequestException
    module.get = unavailable
    module.post = unavailable
    sys.modules["requests"] = module

