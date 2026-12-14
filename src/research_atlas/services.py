from functools import partial
from uuid import uuid4
from ra_engine import run


def uid():
    return str(uuid4())


class ServiceError(RuntimeError):
    def __init__(self, op, error):
        self.op, self.code = op, error["code"]
        super().__init__(op + " · " + self.code + " · " + error["message"])


class Services:
    def __init__(self, core):
        self.core = core
        self.engine = partial(run, core_call=core.call)

    def call(self, op, **payload):
        from ra_engine import OPS

        r = (
            self.engine(
                op, payload, progress=lambda event: None, cancelled=lambda: False
            )
            if op in OPS
            else self.core.call(op, payload)
        )
        if not r["ok"]:
            raise ServiceError(op, r["error"])
        return r["data"]

    def save(self, kind, title, domain="general", links=None, existing=None, **attrs):
        old = existing or {}
        return self.call(
            "record.save",
            request_id=uid(),
            kind=kind,
            id=old.get("id"),
            expected_rev=old.get("rev"),
            fields=dict(
                title=title,
                domain=domain,
                status="pending",
                links=links or [],
                attrs=attrs,
            ),
        )["record"]
