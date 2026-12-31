"""Remake `data/app-stations.json` from the MTA app's map.

Run in order: `mapbox`, `tiles`, `shapes`, then `stations`,
each as `uv run --group scripts python -m scripts.app.<name>`.
Only the first two use the network, and they need the key in `$MTA_APP_MAPBOX_KEY`.
"""
