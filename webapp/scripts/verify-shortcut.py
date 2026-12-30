"""Validate the workflow and verify the AEA signature with macOS tools."""
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
workflow = plistlib.loads((root / "MirrXor-Watch-Sync.unsigned.shortcut").read_bytes())
assert workflow["WFWorkflowName"] == "MirrXor Watch Sync"
actions = workflow["WFWorkflowActions"]
identifiers = [a["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.") for a in actions]
assert identifiers[0] == "text.match"
assert identifiers.count("filter.health.quantity") == 2
assert identifiers.count("repeat.each") == 4
assert identifiers.count("properties.health.quantity") == 10
assert identifiers.count("format.date") == 4
assert identifiers.count("downloadurl") == 1
request = actions[identifiers.index("downloadurl")]["WFWorkflowActionParameters"]
assert request["WFHTTPMethod"] == "POST" and request["WFHTTPBodyType"] == "JSON"
assert request["WFURL"]["Value"]["attachmentsByRange"]["{0, 1}"]["OutputUUID"] == actions[0]["WFWorkflowActionParameters"]["UUID"]
for action, kind in zip(actions, identifiers):
    if kind == "filter.health.quantity":
        params = action["WFWorkflowActionParameters"]
        assert params["WFContentItemLimitNumber"] == 200
        assert params["WFContentItemSortOrder"] == "Latest First"
        filters = params["WFContentItemFilter"]["Value"]["WFActionParameterFilterTemplates"]
        assert filters[1]["Operator"] == 1001 and filters[1]["Values"] == {"Number":"1", "Unit":32}

signed = root.parent / "public/shortcuts/MirrXor-Watch-Sync.shortcut"
data = signed.read_bytes()
assert data[:4] == b"AEA1"
auth = plistlib.loads(data[12:12 + int.from_bytes(data[8:12], "little")])
leaf = auth["SigningCertificateChain"][0]
if sys.platform == "darwin":
    with tempfile.TemporaryDirectory() as temp:
        key = Path(temp) / "public.pem"
        archive = Path(temp) / "signed.aar"
        key.write_bytes(subprocess.check_output(
            ["openssl", "x509", "-inform", "der", "-noout", "-pubkey"], input=leaf))
        subprocess.run(["aea", "decrypt", "-t", "1", "-sign-pub", key, "-i", signed,
                        "-o", archive], check=True)
        subprocess.run(["aa", "extract", "-t", "1", "-i", archive, "-d", temp,
                        "-include-path", "Shortcut.wflow"], check=True)
        embedded = plistlib.loads((Path(temp) / "Shortcut.wflow").read_bytes())
        # macOS also copies the condition into Otherwise and End If.
        actual = embedded["WFWorkflowActions"]
        assert len(actual) == len(actions)
        for original, exported in zip(actions, actual):
            assert original["WFWorkflowActionIdentifier"] == exported["WFWorkflowActionIdentifier"]
            for key, value in original["WFWorkflowActionParameters"].items():
                assert exported["WFWorkflowActionParameters"][key] == value
