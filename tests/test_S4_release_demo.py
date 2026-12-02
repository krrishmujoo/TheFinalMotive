"""S4 Release-demo: the scripted demo runs end to end in-process."""

from scripts import release_demo


def test_demo_runs_end_to_end(capsys):
    release_demo.main([])
    out = capsys.readouterr().out
    assert "1. Owner: store data is loaded" in out
    assert "3. Owner: dashboard shows the engagement" in out
    assert "Demo complete" in out


def test_dashboard_site_is_hosted_as_a_single_page_app():
    text = open("render.yaml").read()
    dashboard = text[text.index("name: motive-dashboard"):]
    assert "staticPublishPath: dashboard/dist" in dashboard
    assert "source: /*" in dashboard and "destination: /index.html" in dashboard
    assert "VITE_MOTIVE_API" in dashboard
    assert "https://motive-dashboard.onrender.com" in text[:text.index("name: motive-store")]
