"""Offline contract mocks. Nothing here contacts any provider."""
from worldd.broker import Adapter, Handle, default_adapters

STROKE = {"type": "paint.add_strokes", "args": {"strokes": [{"points": [[0.1, 0.1], [0.9, 0.9]], "color": "#453F90"}]}}


class Mock(Handle):
    def __init__(self, request):
        self.request, self.result, self.cancelled = request, None, False

    def poll(self):
        return self.result

    def cancel(self):
        self.cancelled = True

    def succeed(self, actions=None):
        default = STROKE if self.request["context"]["tool"] == "paint" else {"type": "notebook.write", "args": {"text": "mock line"}}
        self.result = {"status": "succeeded", "actions": actions or [default]}


def adapters(launched, launch=None, **overrides):
    def default(request):
        launched.append(Mock(request))
        return launched[-1]

    options = {"billing": "subscription", "bounded": True, **overrides}
    return default_adapters() + [Adapter("mock.task", "claude", "task", ("creative_design",), "Mock",
                                         launch=launch or default, **options)]


ENABLE = {"routes": {"creative_design": "mock.task"},
          "limits": {"onlyWhileWatched": False, "maxCloudAttempts": 100, "maxConcurrentCloud": 1, "maxWorkerMsPerWindow": 86_400_000}}
