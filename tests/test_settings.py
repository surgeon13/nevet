"""⚙️ Settings: the gear at the top of every page for members, the page with your account, the look, this farm (more
for admins) and System (the live logs and facts about the computer); System is no longer on the brain's ring."""
import sysinfo


def test_settings_page(member, admin, guest):
    html = member.get("/settings").get_data(as_text=True)
    assert "⚙️ Settings" in html and "Live system logs" in html and "Nevet version" in html and "Account and password" in html
    assert "Recycle bin" not in html and "Visitors" not in html                     # (admins only)
    html = admin.get("/settings").get_data(as_text=True)
    assert "Recycle bin" in html and "Visitors" in html and "invite code" in html
    assert guest.get("/settings").status_code in (302, 303)


def test_gear_in_the_top_bar_and_not_on_the_ring(member, guest):
    html = member.get("/").get_data(as_text=True)
    assert 'class="nav-settings' in html and 'href="/settings"' in html
    assert 'data-label="System"' not in html and 'data-label="System 🔒"' not in html
    assert 'class="nav-settings' not in guest.get("/").get_data(as_text=True)
    assert 'nav-settings is-here' in member.get("/logs").get_data(as_text=True)    # (System lives under Settings)


def test_system_facts():
    v = sysinfo.version()
    assert set(v) == {"commit", "branch"}
    facts = dict(sysinfo.facts(__file__))
    assert facts["Python"] and facts["Running on"] and "Up for" in facts and "Database" in facts
