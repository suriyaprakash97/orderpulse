"""Real Azure SDK producer/consumer against loopback emulators.

Raw event archived to Azurite before a durable inbox ACK, then checkpointed.
The broker is at-least-once: retrying the same event can create duplicate inbox
rows; the transactional journal and projection make business effects idempotent.
No environment-provided cloud connection strings are accepted.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import urllib.request
import threading
from orderpulse.demo import scenario

# Microsoft's public emulator-only key; not a secret or a real Azure credential.
EVENT_HUB_CONNECTION = (
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;"
)
HUB = "orderpulse-events"
GROUP = "orderpulse-lab"
AZURITE = ("DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
           "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
           "BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;")
ARCHIVE = "orderpulse-raw"
CHECKPOINTS = "orderpulse-checkpoints"
API = "http://127.0.0.1:8080/api/events"


def publish(events: list[object]) -> int:
    from azure.eventhub import EventHubProducerClient, EventData
    if not 1 <= len(events) <= 500:
        raise ValueError("1–500 events required")
    with EventHubProducerClient.from_connection_string(EVENT_HUB_CONNECTION, eventhub_name=HUB) as producer:
        # Per-entity partition key scales across independent aggregate snapshots;
        # platform still handles out-of-order versions and duplicates.
        for event in events:
            key = str(event.get("tenant_id","unknown")) + "|" + str(event.get("entity_id","unknown")) if isinstance(event,dict) else "quarantine"
            batch = producer.create_batch(partition_key=key)
            batch.add(EventData(json.dumps(event, allow_nan=False)))
            producer.send_batch(batch)
    return len(events)


def durable_submit(raw: bytes) -> int:
    try:
        if len(raw) > 60_000:
            raise ValueError("Oversized broker message")
        data = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid number")))
    except (UnicodeDecodeError, ValueError):
        # Keep undecodable data in the blob archive; quarantine metadata locally.
        data = {"invalid_encoding": True, "archive_sha256": hashlib.sha256(raw).hexdigest()}
    # The local API treats an array as a batch. Wrap the broker event once
    # so an invalid array payload is quarantined as one event instead.
    body = json.dumps([data], allow_nan=False).encode("utf-8")
    request = urllib.request.Request(API, data=body, headers={"Content-Type":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
        if response.status != 202:
            raise RuntimeError("durable inbox did not acknowledge")
        return json.load(response)["accepted_into_inbox"][0]


def consume():
    from azure.eventhub import EventHubConsumerClient
    from azure.eventhub.extensions.checkpointstoreblob import BlobCheckpointStore
    from azure.storage.blob import BlobServiceClient
    from azure.core.exceptions import ResourceExistsError
    # Azurite emulator connection uses localhost and Microsoft's public test account.
    service = BlobServiceClient.from_connection_string(AZURITE)
    for name in (ARCHIVE,CHECKPOINTS):
        try:
            service.create_container(name)
        except ResourceExistsError:
            pass
    archive = service.get_container_client(ARCHIVE)
    checkpoint = BlobCheckpointStore.from_connection_string(AZURITE, CHECKPOINTS)
    client = EventHubConsumerClient.from_connection_string(EVENT_HUB_CONNECTION,
        eventhub_name=HUB, consumer_group=GROUP, checkpoint_store=checkpoint)

    blocked_partitions = set()
    blocked_lock = threading.Lock()

    def on_event(context,event):
        if event is None:
            return
        partition = context.partition_id
        with blocked_lock:
            if partition in blocked_partitions:
                return  # Never checkpoint past a failed event. Restart consumer.
        try:
            raw = b"".join(event.body)
            digest = hashlib.sha256(raw).hexdigest()
            name = f"partition-{partition}/{event.sequence_number}-{digest}.json"
            try:
                archive.upload_blob(name, raw, overwrite=False)
            except ResourceExistsError:
                pass
            row_id = durable_submit(raw)
            context.update_checkpoint(event)
            print(f"Archived partition {partition}, sequence {event.sequence_number}, inbox row {row_id}", flush=True)
        except Exception as exc:
            with blocked_lock:
                blocked_partitions.add(partition)
            print(f"Partition {partition} blocked ({type(exc).__name__}); restore the local service and restart the consumer.",flush=True)
    print("Listening on local Event Hubs emulator; Ctrl+C to stop.",flush=True)
    with client:
        client.receive(on_event=on_event,starting_position="-1")


def main():
    parser=argparse.ArgumentParser(description="Optional local Azure SDK bridge")
    parser.add_argument("action", choices=["publish","consume"])
    parser.add_argument("--count", type=int, default=40)
    args=parser.parse_args()
    if args.action=="consume":
        consume()
    else:
        print(f"Published {publish(scenario(args.count))} synthetic events to localhost.")
if __name__=="__main__":
    main()
