"""Read-only OPC UA client adapter (optional dependency: pip install asyncua). For use from an approved plant gateway or DMZ host only.
It exposes read and nothing else; no write, call or subscription-modify service is wrapped. NOT exercised against a live server in this release."""
class OpcUaReader:
    QUALITY = {0: "GOOD", 1: "UNCERTAIN", 2: "BAD"}
    def __init__(self, url, tag_map: dict): self.url, self.map = url, tag_map
    async def read(self):
        try: from asyncua import Client
        except ImportError as e: raise RuntimeError("asyncua is not installed; see docs/commissioning.md") from e
        out = []
        async with Client(self.url) as c:
            for tag, node in self.map.items():
                dv = await c.get_node(node).read_data_value(raise_on_bad_status=False); code = dv.StatusCode.value >> 30
                out.append(dict(tag=tag, value=dv.Value.Value if dv.Value else None, event_time_utc=str(dv.SourceTimestamp), receipt_time_utc=str(dv.ServerTimestamp), quality=self.QUALITY.get(code, "BAD")))
        return out
