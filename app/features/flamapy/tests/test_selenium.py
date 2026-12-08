"""Browser-driven end-to-end tests for flamapy.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test flamapy --e2e

flamapy has no page of its own: its analysis and export endpoints are
reached from the dataset page, where every UVL model has a "Check" menu
with the syntax check and an "Export" menu with the Glencoe, DIMACS and
SPLOT conversions. These tests drive that menu on a seeded model and
download each conversion the way the page links do, from the app origin.

Everything here is read-only: the exports are written to a temporary file
that the route removes right after the response is sent.
"""

import json

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

# Seeded dataset: three UVL files, all copies of the same "Chat" model.
SAMPLE_DOI = "10.1234/dataset1"
SAMPLE_ROOT_FEATURE = "Chat"

FETCH_EXPORT = """
const url = arguments[0];
const done = arguments[arguments.length - 1];
fetch(url)
    .then(response => response.text().then(body => done({
        status: response.status,
        disposition: response.headers.get('Content-Disposition') || '',
        body: body,
    })))
    .catch(error => done({status: -1, disposition: '', body: String(error)}));
"""


def _open_dataset(driver, host):
    driver.get(f"{host}/doi/{SAMPLE_DOI}/")
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href^="/file/download/"]')),
    )


def _first_file(driver):
    """Id and name of the first UVL model listed on the dataset page."""
    link = driver.find_element(By.CSS_SELECTOR, 'a[href^="/file/download/"]')
    file_id = link.get_attribute("href").rstrip("/").rsplit("/", 1)[-1]
    name = (
        link.find_element(By.XPATH, "ancestor::div[contains(@class, 'list-group-item')][1]")
        .find_element(By.CSS_SELECTOR, "div.col-8")
        .text.splitlines()[0]
        .strip()
    )
    return file_id, name


def _export_href(driver, file_id, label):
    """Path behind one entry of the model's "Export" menu."""
    menu = driver.find_element(By.CSS_SELECTOR, f'ul[aria-labelledby="btnGroupDropExport{file_id}"]')
    for item in menu.find_elements(By.CSS_SELECTOR, "a.dropdown-item"):
        if item.get_attribute("textContent").strip() == label:
            return item.get_attribute("href")
    raise AssertionError(f"No '{label}' export for file {file_id}")


def _download(driver, url):
    driver.set_script_timeout(60)
    return driver.execute_async_script(FETCH_EXPORT, url)


def test_syntax_check_from_the_check_menu_marks_a_seeded_model_as_valid():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, _ = _first_file(driver)

        result = driver.find_element(By.ID, f"check_{file_id}")
        assert result.text.strip() == ""

        driver.find_element(By.ID, f"btnGroupDrop{file_id}").click()
        menu = f'ul[aria-labelledby="btnGroupDrop{file_id}"]'
        WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, f"{menu} a[onclick=\"checkUVL('{file_id}')\"]")),
        ).click()

        WebDriverWait(driver, 30).until(
            EC.text_to_be_present_in_element((By.ID, f"check_{file_id}"), "Valid Model"),
        )
        assert "Errors" not in result.text
    finally:
        close_driver(driver)


def test_export_menu_offers_every_conversion_for_the_listed_model():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, _ = _first_file(driver)

        driver.find_element(By.ID, f"btnGroupDropExport{file_id}").click()
        menu = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, f'ul[aria-labelledby="btnGroupDropExport{file_id}"]')),
        )

        labels = [item.text.strip() for item in menu.find_elements(By.CSS_SELECTOR, "a.dropdown-item")]
        assert labels == ["UVL", "Glencoe", "DIMACS", "SPLOT"]
        assert _export_href(driver, file_id, "Glencoe").endswith(f"/flamapy/to_glencoe/{file_id}")
        assert _export_href(driver, file_id, "DIMACS").endswith(f"/flamapy/to_cnf/{file_id}")
        assert _export_href(driver, file_id, "SPLOT").endswith(f"/flamapy/to_splot/{file_id}")
    finally:
        close_driver(driver)


def test_glencoe_export_downloads_the_model_as_json():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, name = _first_file(driver)

        result = _download(driver, _export_href(driver, file_id, "Glencoe"))

        assert result["status"] == 200
        assert "attachment" in result["disposition"]
        assert f"{name}_glencoe.txt" in result["disposition"]
        model = json.loads(result["body"])
        assert model["id"] == f"FM_{SAMPLE_ROOT_FEATURE}"
        assert SAMPLE_ROOT_FEATURE in model["features"]
    finally:
        close_driver(driver)


def test_dimacs_export_downloads_the_model_as_cnf():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, name = _first_file(driver)

        result = _download(driver, _export_href(driver, file_id, "DIMACS"))

        assert result["status"] == 200
        assert f"{name}_cnf.txt" in result["disposition"]
        lines = result["body"].splitlines()
        # DIMACS opens with the problem line and names every variable in a comment.
        assert lines[0].startswith("p cnf ")
        assert f"c 1 {SAMPLE_ROOT_FEATURE}" in lines
    finally:
        close_driver(driver)


def test_splot_export_downloads_the_model_as_splot_xml():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, name = _first_file(driver)

        result = _download(driver, _export_href(driver, file_id, "SPLOT"))

        assert result["status"] == 200
        assert f"{name}_splot.txt" in result["disposition"]
        assert f'<feature_model name="{SAMPLE_ROOT_FEATURE}">' in result["body"]
    finally:
        close_driver(driver)
