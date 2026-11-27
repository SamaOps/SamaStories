from scripts import gpu_smoke


def test_smoke_runs_on_fake_backend():
    est = gpu_smoke.main(["--pictures", "1", "--clips", "1"])
    assert est["gpu_minutes_per_story"] >= 0 and est["seconds_per_clip"] is not None
