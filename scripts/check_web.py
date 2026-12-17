"""Exercise the running local app in an isolated Chromium profile."""

import argparse

from playwright.sync_api import expect, sync_playwright


def check(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8765/")
    page.set_default_timeout(20000)
    question = page.locator("#question")
    question.fill("Мои предки из Молдовы, село Борчаг. Фамилия Лунгу.")
    question.press("Enter")
    expect(page.locator(".answer-summary")).to_contain_text("LUNGU", timeout=20000)
    page.locator(".citation").first.click()
    expect(page.locator(".inline-source a")).to_have_attribute(
        "href", "https://drive.google.com/file/d/1NSVZHNVD6ExkLl3P1gVAnH1iZoA93mUJ/view#page=335",
    )
    page.locator(".save-family").click()
    page.get_by_text("Не сохранять", exact=True).click()
    assert not page.evaluate("localStorage.length")
    page.locator(".save-family").click()
    page.get_by_text("Сохранить", exact=True).click()
    page.reload()
    expect(page.locator(".turn")).to_have_count(0)
    page.get_by_text("Заметки", exact=True).click()
    page.get_by_text("Вставить в чат").click()
    expect(question).to_have_value("Фамилия: Лунгу. Страна: Молдова. Место: Борчаг")
    question.press("Enter")
    expect(page.locator(".answer-summary")).to_contain_text("LUNGU", timeout=20000)
    question.fill("Дмитрий, 1914")
    question.press("Enter")
    expect(page.locator(".turn:nth-child(2) .answer-summary")).to_contain_text("Dumitru", timeout=20000)
    expect(page.locator(".turn:nth-child(2) .answer-summary")).not_to_contain_text("Grigore")
    page.get_by_text("Составить запрос в архив", exact=True).click()
    expect(page.locator(".turn:last-child .answer-summary")).to_contain_text("Лунгу Дмитрий")
    page.get_by_text("Заметки", exact=True).click()
    page.get_by_label("Редактировать заметку").click()
    page.locator("#note-text").fill("Тестовая заметка")
    page.get_by_text("Сохранить", exact=True).click()
    page.get_by_label("Удалить заметку").click()
    page.get_by_text("Удалить", exact=True).click()
    expect(page.locator(".note-list li")).to_have_count(0)
    page.get_by_label("Закрыть", exact=True).click()
    page.locator(".history-choice input").click()
    page.get_by_text("Сохранять", exact=True).click()
    page.reload()
    expect(page.locator(".turn")).to_have_count(3)
    page.locator(".new-chat").click()
    page.get_by_text("Кто родители Ethel Eliza Merrill в записи о браке?", exact=True).click()
    expect(page.locator(".family-node")).to_have_count(3, timeout=20000)
    page.set_viewport_size({"width": 375, "height": 720})
    page.get_by_label("Материалы дела").click()
    expect(page.locator(".family-graph")).to_be_visible()
    page.locator(".source-row").first.click()
    expect(page.locator(".inline-source")).to_be_visible()
    assert page.evaluate("document.querySelector('.conversation-scroll').scrollWidth <= innerWidth")
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="e.g. chrome or msedge")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=parser.parse_args().channel)
        check(browser.new_page(viewport={"width": 1280, "height": 800}))
        browser.close()
    print("Desktop and mobile scenarios passed.")
