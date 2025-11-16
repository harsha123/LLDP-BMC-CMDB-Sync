  #!/usr/bin/env python3
"""
lldp_cmdb_sync.py

Synchronize LLDP + BMC inventory data into a CMDB via REST API.

- Input:
    lldp_inventory.csv: switch,local_port,neighbor_name,neighbor_port
    bmc_inventory.csv: hostname,serial,rack,u_position,mgmt_ip
- Output:
    Sends normalized JSON to CMDB API (create/update)

This script is a simplified example used to demonstrate
a real data center automation project.
"""

import csv
import json
import logging
import os
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

CMDB_URL = os.getenv("CMDB_URL", "https://cmdb.example.com/api/devices")
CMDB_TOKEN = os.getenv("CMDB_TOKEN", "REPLACE_ME")


@dataclass
class LLDPEdge:
    switch: str
    local_port: str
    neighbor_name: str
    neighbor_port: str


@dataclass
class BMCRecord:
    hostname: str
    serial: str
    rack: str
    u_position: str
    mgmt_ip: str


def load_lldp(path: str) -> List[LLDPEdge]:
    edges: List[LLDPEdge] = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            edges.append(
                LLDPEdge(
                    switch=row["switch"].strip(),
                    local_port=row["local_port"].strip(),
                    neighbor_name=row["neighbor_name"].strip(),
                    neighbor_port=row["neighbor_port"].strip(),
                )
            )
    logging.info("Loaded %d LLDP edges from %s", len(edges), path)
    return edges


def load_bmc(path: str) -> Dict[str, BMCRecord]:
    records: Dict[str, BMCRecord] = {}
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            hostname = row["hostname"].strip().lower()
            records[hostname] = BMCRecord(
                hostname=hostname,
                serial=row["serial"].strip(),
                rack=row["rack"].strip(),
                u_position=row["u_position"].strip(),
                mgmt_ip=row["mgmt_ip"].strip(),
            )
    logging.info("Loaded %d BMC records from %s", len(records), path)
    return records


def build_cmdb_payload(
    bmc: BMCRecord,
    lldp_edges: List[LLDPEdge]
) -> dict:
    """Build a normalized JSON payload for the CMDB from BMC + LLDP data."""
    # Get all network ports connected to this host
    network_interfaces = []
    for edge in lldp_edges:
        if edge.neighbor_name.lower() == bmc.hostname:
            network_interfaces.append(
                {
                    "switch": edge.switch,
                    "switch_port": edge.local_port,
                    "server_port": edge.neighbor_port,
                }
            )

    payload = {
        "hostname": bmc.hostname,
        "serial": bmc.serial,
        "rack": bmc.rack,
        "u_position": bmc.u_position,
        "mgmt_ip": bmc.mgmt_ip,
        "network_interfaces": network_interfaces,
        "tags": ["auto-discovered", "lldp-sync"],
    }
    return payload


def cmdb_upsert_device(payload: dict) -> bool:
    """Create or update device in CMDB."""
    headers = {
        "Authorization": f"Bearer {CMDB_TOKEN}",
        "Content-Type": "application/json",
    }

    logging.info("Syncing %s to CMDB", payload["hostname"])
    try:
        resp = requests.post(CMDB_URL, headers=headers, data=json.dumps(payload))
        if resp.status_code not in (200, 201):
            logging.error(
                "CMDB error for %s: %s %s",
                payload["hostname"],
                resp.status_code,
                resp.text[:200],
            )
            return False
        return True
    except Exception as e:
        logging.exception("Failed to sync %s to CMDB: %s", payload["hostname"], e)
        return False


def main(lldp_path: str, bmc_path: str):
    lldp_edges = load_lldp(lldp_path)
    bmc_records = load_bmc(bmc_path)

    success = 0
    for hostname, bmc in bmc_records.items():
        payload = build_cmdb_payload(bmc, lldp_edges)
        if cmdb_upsert_device(payload):
            success += 1

    logging.info(
        "Sync complete. %d/%d devices updated successfully.",
        success,
        len(bmc_records),
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} lldp_inventory.csv bmc_inventory.csv")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
