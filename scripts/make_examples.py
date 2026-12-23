"""Rebuild the bundled example data: replay CSV, templates, example XLSX/CSV results and config JSON schemas."""
import csv, json
from _common import ROOT
from app.domain.config import PlantConfig
from app.domain.schemas import BatchIn, EventIn, TelemetryIn
from app.physics.converter import ConverterTwin
from app.integrations.synthetic import SyntheticPlant
from app.integrations.csv_replay import record, COLS
from app.services import report_service as R
tw = ConverterTwin(batch_id="demo-001"); csvt = record(SyntheticPlant(tw, seed=77, util=0.96, loss=1.15)); (ROOT / "data/demo/replay_example.csv").write_text(csvt)
with open(ROOT / "data/templates/replay_template.csv", "w", newline="") as f: f.write("\n".join(csvt.splitlines()[:14]) + "\n")
b = ConverterTwin(batch_id="demo-001"); b.run(20 * 3600); m = dict(batch_id="demo-001", name="Default synthetic batch", mode="SIMULATION", status="COMPLETE")
(ROOT / "data/demo/default_batch_trajectory.csv").write_text(R.to_csv(b)); (ROOT / "data/demo/default_batch_report.xlsx").write_bytes(R.to_xlsx(b, m)); (ROOT / "data/demo/default_batch_report.html").write_text(R.to_html(b, m), encoding="utf-8")
from openpyxl import Workbook
wb = Workbook(); ws = wb.active; ws.title = "replay"; ws.append(COLS); [ws.append(r) for r in list(csv.reader(csvt.splitlines()))[1:12]]; n = wb.create_sheet("notes"); n.append(["Save the 'replay' sheet as CSV (UTF-8) before import. time_s is seconds from batch start; leave blanks for missing values, never zero."]); wb.save(ROOT / "data/templates/replay_template.xlsx")
s = ROOT / "config/schemas"; s.mkdir(exist_ok=True)
for name, c in (("plant_config", PlantConfig), ("batch_create", BatchIn), ("event", EventIn), ("telemetry", TelemetryIn)): (s / f"{name}.schema.json").write_text(json.dumps(c.model_json_schema(), indent=1))
print("examples written")
