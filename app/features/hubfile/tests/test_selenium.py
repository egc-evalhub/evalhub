"""Browser-driven end-to-end tests for hubfile.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test hubfile --e2e

hubfile has no page of its own: its view and download endpoints are used
by the dataset page, whose "View" button opens the stored UVL file in a
modal and whose download links serve the same file as an attachment.
These tests drive that page on a seeded dataset. Downloads are fetched from
the app origin, the way the links resolve them, because a file saved by a
remote browser is not reachable from the test.

The only writes are the view and download records that every visit adds,
exactly as in normal use; the stored files are never modified.
"""

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

# Seeded dataset and the three UVL files stored under it.
SAMPLE_DOI = "10.1234/dataset1"
SAMPLE_FILES = {"file1.uvl", "file2.uvl", "file3.uvl"}

# Far above the twelve seeded hubfiles.
MISSING_FILE_ID = 999999

FETCH_FILE = """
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


def _listed_files(driver):
    """(id, name) of every UVL file listed on the dataset page."""
    files = []
    for link in driver.find_elements(By.CSS_SELECTOR, 'a[href^="/file/download/"]'):
        file_id = link.get_attribute("href").rstrip("/").rsplit("/", 1)[-1]
        name = (
            link.find_element(By.XPATH, "ancestor::div[contains(@class, 'list-group-item')][1]")
            .find_element(By.CSS_SELECTOR, "div.col-8")
            .text.splitlines()[0]
            .strip()
        )
        files.append((file_id, name))
    return files


def _fetch(driver, path):
    driver.set_script_timeout(30)
    return driver.execute_async_script(FETCH_FILE, path)


def test_view_button_shows_the_stored_file_and_links_its_download():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        file_id, _ = _listed_files(driver)[0]

        driver.find_element(By.CSS_SELECTOR, f"button[onclick=\"viewFile('{file_id}')\"]").click()
        viewer = WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "fileContent")))
        # textContent rather than text: the viewer keeps the file's own whitespace.
        content = viewer.get_attribute("textContent")

        download_button = driver.find_element(By.ID, "downloadButton")
        assert download_button.get_attribute("href").endswith(f"/file/download/{file_id}")

        # The modal must show exactly the bytes the download serves.
        downloaded = _fetch(driver, f"/file/download/{file_id}")
        assert downloaded["status"] == 200
        assert content.replace("\r\n", "\n") == downloaded["body"].replace("\r\n", "\n")
    finally:
        close_driver(driver)


def test_every_listed_file_downloads_as_an_attachment_with_its_own_name():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        _open_dataset(driver, host)
        files = _listed_files(driver)

        assert {name for _, name in files} == SAMPLE_FILES
        for file_id, name in files:
            result = _fetch(driver, f"/file/download/{file_id}")

            assert result["status"] == 200
            assert "attachment" in result["disposition"]
            assert name in result["disposition"]
            assert result["body"].startswith("features")
    finally:
        close_driver(driver)


@pytest.mark.parametrize("endpoint", ["/file/view", "/file/download"])
def test_unknown_file_ids_are_not_found(endpoint):
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(host)

        result = _fetch(driver, f"{endpoint}/{MISSING_FILE_ID}")

        assert result["status"] == 404
    finally:
        close_driver(driver)
