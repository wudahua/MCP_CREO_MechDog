"""Creo 10 comparison of the shipped three_smooth seed and a truncated copy."""

import argparse
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from creo_mechdog import bridge, generic_bridge, seeds
from tools.live_tests.test_feedback0430_live import wait_job

EXPECTED_HASH = "0334374eab104bb2355129da243403a8681b6a1d9246b3285706e46ef3070d9e"
SECTIONS = [
    {
        "op": "sketch",
        "label": f"section_{index}",
        "plane": "XY",
        "offset": offset,
        "entities": [{"type": "rectangle", "name": "square", "min": [-10, -10], "max": [10, 10]}],
    }
    for index, offset in enumerate([0, 20, 40])
]


def run() -> dict:
    selected = seeds.validate_seed("three_smooth")
    path = Path(selected["seed_file"])
    source_bytes = path.read_bytes()
    assert hashlib.sha256(source_bytes).hexdigest() == EXPECTED_HASH
    assert selected["seed_file_diagnostic"]["creo_file_version"] == "10.0.0.0", selected
    accepted = generic_bridge.new_loft_part(
        None, None, SECTIONS, model_name=f"seed_cmp_{uuid4().hex[:10]}", interpolation="smooth"
    )
    preflight = accepted["seed_preflight"]
    assert preflight["seed"]["sha256"] == EXPECTED_HASH, preflight
    assert preflight["seed_file_diagnostic"]["creo_file_version"] == "10.0.0.0", preflight
    assert preflight["verdict"] == "compatible" and preflight["session_loadable"] is None
    assert (
        any(
            row["status"] == "loaded" and row["creo_release_numeric"] == 42
            for row in preflight["native_compatibility"]["observations"]
        )
        or preflight["native_compatibility"]["observations"] == []
    ), preflight
    good = wait_job(accepted["job_id"])
    result = good["result"]
    assert good["status"] == "succeeded" and result["saved_file_reloaded_and_verified"] is True
    assert result["seed_load_evidence"]["seed_sha256"] == EXPECTED_HASH
    volume = generic_bridge.inspect_model(good["model_id"])["inspection"]["volume_mm3"]
    assert math.isclose(volume, 16000, abs_tol=0.01), volume

    with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
        damaged = Path(temp) / "damaged.prt.2"
        damaged.write_bytes(source_bytes[: source_bytes.index(b"#UGC_TOC")])
        rejected = generic_bridge.new_loft_part(
            str(damaged),
            selected["seed_feature_id"],
            SECTIONS,
            model_name=f"seed_bad_{uuid4().hex[:10]}",
            interpolation="smooth",
        )
        bad_preflight = rejected["seed_preflight"]
        assert bad_preflight["verdict"] == "unverified", bad_preflight
        assert bad_preflight["seed_file_diagnostic"]["creo_file_version"] == "10.0.0.0"
        bad = wait_job(rejected["job_id"])

    assert path.read_bytes() == source_bytes
    assert bad["status"] == "failed", bad
    bad_evidence = bad["result"]["seed_load_evidence"]
    assert bad_evidence["status"] == "load_failed", bad_evidence
    assert bad_evidence["seed_sha256"] != EXPECTED_HASH
    diagnosis = bad_evidence["failure_diagnosis"]
    assert diagnosis["creo_file_version"] == "10.0.0.0", diagnosis
    assert diagnosis["cause"] == "undetermined_by_error_alone", diagnosis
    return {
        "worker": bridge.worker_build_identity(),
        "good_job": good["job_id"],
        "saved_file_reloaded_and_verified": True,
        "seed_sha256": EXPECTED_HASH,
        "preflight": preflight,
        "volume_mm3": volume,
        "bad_job": bad["job_id"],
        "bad_preflight": bad_preflight,
        "bad_evidence": bad_evidence,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.parse_args()
    report = run()
    output = ROOT / "build" / f"bug034_seed_comparison_{report['good_job'][:8]}.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(output)
