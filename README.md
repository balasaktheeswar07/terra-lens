# Terra Lens Modules 10 and 11

## REST API

Initialize the SQLite database and run the integration server with:

```powershell
uvicorn modules.api:app --port 8000
```

The API enables CORS for all origins and exposes health, dashboard stats, record filtering, status updates, JSON/CSV downloads, and audit logs.

## GIS integration

After the existing upload workflow saves a record, call:

```python
from modules.upload_ui import geotag_after_save

geotag_after_save(saved_record)
```

To display the map in Streamlit:

```python
from modules.gis_module import render_records_map

render_records_map()
```

Nominatim requests use the `TerraLens/1.0` user agent and a ten-second timeout. Records without coordinates are skipped by the map data flow.
