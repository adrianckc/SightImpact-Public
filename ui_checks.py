from pathlib import Path


def check(page, exported):
    assert exported["scenario"]["lost"] == 5
    page.get_by_label("Lost pairs only").check()
    assert page.locator(".coverage tbody tr").count() == 5
    page.get_by_role("button", name="Try lowest cost").click()
    page.get_by_text("Within coverage limits").wait_for()
    assert page.locator(".metrics b").nth(2).inner_text() == "0"
    page.get_by_role("button", name="Restore baseline").click()
    page.locator(".metrics b").first.get_by_text("0.00", exact=True).wait_for()
    page.get_by_label("Log source").select_option("Identity")
    page.get_by_label("Retention days").fill("7")
    page.get_by_role("button", name="Run scenario").click()
    page.get_by_text("Coverage requirement missed").wait_for()
    for kind, path, new in [
        ("sigma", "rules/process.yml", "T1036"),
        ("sentinel", "rules/identity.json", "T1078.004"),
    ]:
        page.get_by_text("Import a Sigma or Sentinel rule").click()
        page.get_by_label("Rule format").select_option(kind)
        page.get_by_label("Rule input").fill(Path(path).read_text(encoding="utf8"))
        page.get_by_role("button", name="Preview path").click()
        page.get_by_role("button", name="Add rule").click()
        page.locator(".coverage").get_by_text(new, exact=True).first.wait_for()
