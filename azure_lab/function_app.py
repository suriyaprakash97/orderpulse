"""Optional Azure Functions Python v2 local HTTP producer.

Run only with Azure Functions Core Tools and local.settings.json pointed at
Azurite. For simple demonstrations, use the direct SDK bridge instead.
"""
import json
import os
import azure.functions as func
from bridge import publish

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="retail-events", methods=["POST"])
def ingest(req: func.HttpRequest) -> func.HttpResponse:
    # Refuse a cloud-hosted invocation and non-emulator Functions storage.
    if os.getenv("WEBSITE_INSTANCE_ID") or os.getenv("AzureWebJobsStorage") != "UseDevelopmentStorage=true":
        return func.HttpResponse("Local emulator only", status_code=403)
    try:
        event = req.get_json()
        events = event if isinstance(event,list) else [event]
        count = publish(events)
    except (TypeError, ValueError):
        return func.HttpResponse("Invalid event batch",status_code=400)
    return func.HttpResponse(json.dumps({"published":count}),status_code=202,mimetype="application/json")
