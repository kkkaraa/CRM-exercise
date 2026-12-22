"""Settings. The CRM token comes from the environment, never from code."""
import os

BASE_URL = os.environ.get(
    "BELLHAVEN_BASE_URL", "https://analyst-assessment-production.up.railway.app"
).rstrip("/")
API_BASE = f"{BASE_URL}/api/v1"
CRM_TOKEN = os.environ.get("CRM_TOKEN", "")

PARENT_NAME = "Bellhaven Senior Living (Parent Account)"
DB_PATH = os.environ.get("BELLHAVEN_DB", "bellhaven.db")

# Website care offerings -> CRM care_type vocabulary
CARE_MAP = {
    "assisted living": "Assisted Living",
    "memory support": "Memory Care",
    "short-term rehabilitation & nursing": "Skilled Nursing",
    "independent living": "Independent Living",
}
