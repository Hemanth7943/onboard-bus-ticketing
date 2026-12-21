"""Tests for the home page, templates, and web views."""


def test_home_page_status_and_template_loading(client):
    """Verify home page loads successfully with HTTP 200 and renders templates."""
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    # Verify project name branding
    assert "On-Board Digital Bus Ticketing System" in html

    # Verify college prototype identification
    assert "College Prototype" in html or "COLLEGE PROTOTYPE" in html

    # Verify demo bus BMTC 401M identification
    assert "401M" in html
    assert "BMTC" in html
    assert "Yeshwantpur" in html
    assert "Kengeri" in html

    # Verify navbar and footer layout rendered
    assert "navbar" in html
    assert "footer" in html


def test_about_page_status_and_prototype_info(client):
    """Verify about page renders with HTTP 200 and describes the prototype."""
    response = client.get("/about")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert "About the Project" in html
    assert "Academic Prototype" in html
    assert "BMTC" in html
    assert "401M" in html


def test_route_page_displays_bmtc_401m_stages(client):
    """Verify route page renders all stages and fare info with HTTP 200."""
    response = client.get("/route")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert "Route 401M" in html
    assert "Sample fare" in html
    assert "Yeshwantpur TTMC" in html
    assert "Kengeri TTMC" in html
