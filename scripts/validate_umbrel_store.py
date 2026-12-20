from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
store = yaml.safe_load((ROOT / "umbrel-app-store.yml").read_text())
assert set(("id", "name")) <= set(store), "Store manifest needs id and name"
store_id = store["id"]
assert store_id and all(c.islower() or c == "-" for c in store_id), "Store id must use lowercase letters and hyphens"

app_dirs = [p for p in ROOT.iterdir() if p.is_dir() and (p / "umbrel-app.yml").is_file()]
assert app_dirs, "No app directories with umbrel-app.yml found"

for app_dir in app_dirs:
    manifest = yaml.safe_load((app_dir / "umbrel-app.yml").read_text())
    app_id = manifest["id"]
    assert app_dir.name == app_id, f"{app_dir.name} must match manifest id {app_id}"
    assert app_id.startswith(store_id + "-"), f"{app_id} must start with store id {store_id}-"
    assert (app_dir / "docker-compose.yml").is_file(), f"{app_id} is missing docker-compose.yml"
    assert (app_dir / "icon.jpg").is_file(), f"{app_id} is missing icon.jpg"
    compose = yaml.safe_load((app_dir / "docker-compose.yml").read_text())
    assert "app_proxy" in compose["services"], f"{app_id} is missing app_proxy"
    assert "server" in compose["services"], f"{app_id} is missing server service"
    assert compose["services"]["app_proxy"]["environment"]["APP_HOST"] == f"{app_id}_server_1"
    assert manifest["port"] == compose["services"]["app_proxy"]["environment"]["APP_PORT"]

print(f"Validated Umbrel store '{store_id}' and {len(app_dirs)} app(s).")
