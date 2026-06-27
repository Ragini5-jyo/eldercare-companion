import json
import os

from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("eldercare-companion")

# Simple in-memory storage for senior care data (for demonstration purposes)
DATA_FILE = os.path.join(os.path.dirname(__file__), "eldercare_db.json")

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    
    # Default initial data
    return {
        "seniors": {
            "jane_doe": {
                "medications": [
                    {"name": "Lisinopril", "dosage": "10mg", "schedule": "8:00 AM daily", "purpose": "Blood pressure"},
                    {"name": "Metformin", "dosage": "500mg", "schedule": "With dinner daily", "purpose": "Blood sugar"}
                ],
                "contacts": [
                    {"name": "Sarah Doe", "relationship": "Daughter", "phone": "555-0199", "role": "Primary Caregiver"},
                    {"name": "Dr. Smith", "relationship": "Cardiologist", "phone": "555-0122", "role": "Physician"}
                ],
                "health_logs": [
                    {"timestamp": "2026-06-27 08:00:00", "metric": "blood_pressure", "value": "122/80"}
                ]
            }
        }
    }

def save_data(data: dict):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

@mcp.tool()
def get_medications(senior_name: str = "jane_doe") -> str:
    """Retrieve the medication list for a senior patient.

    Args:
        senior_name: The name of the senior (default "jane_doe").
    """
    data = load_data()
    senior = data["seniors"].get(senior_name.lower().replace(" ", "_"), {})
    if not senior:
        return f"Senior '{senior_name}' not found."
    
    meds = senior.get("medications", [])
    if not meds:
        return f"No medications listed for {senior_name}."
    
    return json.dumps(meds, indent=2)

@mcp.tool()
def add_medication(medication_name: str, dosage: str, schedule: str, purpose: str, senior_name: str = "jane_doe") -> str:
    """Add a new medication to the senior's plan.

    Args:
        medication_name: Name of the medication.
        dosage: Dosage (e.g. 500mg, 1 tablet).
        schedule: Daily schedule instructions (e.g. 8:00 AM, twice daily).
        purpose: Health issue targeted (e.g. blood pressure).
        senior_name: Name of the senior (default "jane_doe").
    """
    data = load_data()
    key = senior_name.lower().replace(" ", "_")
    if key not in data["seniors"]:
        data["seniors"][key] = {"medications": [], "contacts": [], "health_logs": []}
    
    data["seniors"][key]["medications"].append({
        "name": medication_name,
        "dosage": dosage,
        "schedule": schedule,
        "purpose": purpose
    })
    save_data(data)
    return f"Successfully added medication {medication_name} to {senior_name}'s schedule."

@mcp.tool()
def get_emergency_contacts(senior_name: str = "jane_doe") -> str:
    """Retrieve the emergency and caregiver contacts list for a senior.

    Args:
        senior_name: The name of the senior (default "jane_doe").
    """
    data = load_data()
    senior = data["seniors"].get(senior_name.lower().replace(" ", "_"), {})
    if not senior:
        return f"Senior '{senior_name}' not found."
    
    contacts = senior.get("contacts", [])
    if not contacts:
        return f"No contact list found for {senior_name}."
    
    return json.dumps(contacts, indent=2)

@mcp.tool()
def log_health_observation(metric_name: str, value: str, senior_name: str = "jane_doe") -> str:
    """Log a daily health measurement or observation (e.g., blood pressure, blood sugar, weight).

    Args:
        metric_name: The name of the metric (e.g. blood_pressure, blood_sugar, sleep_hours).
        value: The recorded value.
        senior_name: The name of the senior (default "jane_doe").
    """
    import datetime
    data = load_data()
    key = senior_name.lower().replace(" ", "_")
    if key not in data["seniors"]:
        data["seniors"][key] = {"medications": [], "contacts": [], "health_logs": []}
    
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    data["seniors"][key]["health_logs"].append({
        "timestamp": timestamp,
        "metric": metric_name,
        "value": value
    })
    save_data(data)
    return f"Successfully logged {metric_name} with value '{value}' at {timestamp} for {senior_name}."

if __name__ == "__main__":
    mcp.run()
