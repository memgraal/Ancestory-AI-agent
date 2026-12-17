"""Exercise the running local app in an isolated Chromium profile."""

import argparse

from playwright.sync_api import expect, sync_playwright


def check(page, url="http://127.0.0.1:8765/"):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    page.set_default_timeout(20000)
    question = page.locator("#question")
    question.fill("Мои предки из Молдовы, село Борчаг. Фамилия Лунгу.")
    question.press("Enter")
    expect(page.locator(".answer-summary")).to_contain_text("LUNGU", timeout=20000)
    page.locator(".citation").filter(has_text="Cartea Memoriei").first.click()
    expect(page.locator(".inline-source a")).to_have_attribute(
        "href", "https://drive.google.com/file/d/1NSVZHNVD6ExkLl3P1gVAnH1iZoA93mUJ/view#page=335",
    )
    page.locator(".save-family").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_text("Не сохранять", exact=True).click()
    assert not page.evaluate("localStorage.length")
    page.locator(".save-family").click()
    dialog.get_by_text("Сохранить", exact=True).click()
    page.reload()
    expect(page.locator(".turn")).to_have_count(0)
    page.get_by_role("button", name="Память о семье").click()
    expect(dialog.locator(".note-list li")).to_have_count(0)
    dialog.get_by_label("Закрыть", exact=True).click()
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
    dialog.get_by_text("Сохранить", exact=True).click()
    page.get_by_label("Удалить заметку").click()
    page.get_by_text("Удалить", exact=True).click()
    expect(page.locator(".note-list li")).to_have_count(0)
    page.get_by_label("Закрыть", exact=True).click()
    page.locator(".history-choice input").click()
    page.get_by_text("Сохранять", exact=True).click()
    page.get_by_text("Добавить родственника", exact=True).click()
    page.get_by_label("Имя и годы жизни").fill("Тестовая ветка")
    page.get_by_label("Кем приходится").select_option(label="Мать")
    page.get_by_text("Сохранить связь").click()
    page.get_by_role("button", name="Все кандидаты").click()
    page.get_by_label("Добавить в дерево: LUNGU Dumitru Anghel (1914)").first.click()
    page.get_by_label("Кем приходится").select_option(label="Дед")
    page.get_by_role("combobox", name="Кому").select_option(label="Тестовая ветка")
    page.get_by_text("Сохранить связь").click()
    page.reload()
    expect(page.locator(".turn")).to_have_count(3)
    expect(page.locator(".branch li li")).to_contain_text("LUNGU Dumitru")
    page.locator(".branch li li .text-button").click()
    expect(page.locator(".inline-source")).to_contain_text("Dumitru")
    page.locator(".branch li li .branch-node").click()
    page.get_by_label("Имя и годы жизни").fill("Дмитрий")
    page.get_by_text("Сохранить связь").click()
    page.locator(".branch li li .branch-node").click()
    page.get_by_text("Удалить", exact=True).click()
    page.get_by_text("Подтвердить удаление").click()
    expect(page.locator(".branch li")).to_have_count(1)
    page.locator(".new-chat").click()
    expect(page.locator(".branch li")).to_have_count(0)
    page.get_by_text("Кто родители Ethel Eliza Merrill в записи о браке?", exact=True).click()
    expect(page.locator(".family-node")).to_have_count(3, timeout=20000)
    proposals = page.locator(".proposal")
    proposals.filter(has_text="William F. Merrill").get_by_text("Сохранить", exact=True).click()
    expect(page.locator(".proposal-status.approved")).to_have_count(1)
    proposals.filter(has_text="Lizzie W. Marston").get_by_text("Не сохранять", exact=True).click()
    expect(page.locator(".proposal-status.rejected")).to_have_count(1)
    page.reload()
    page.get_by_role("button", name="Сохранённые связи").click()
    expect(dialog.locator(".tree-edge")).to_have_count(1)
    dialog.get_by_role("button", name="William F. Merrill", exact=False).press("Enter")
    expect(dialog.locator(".link-card a")).to_have_attribute(
        "href", "https://archive.org/details/annualreportamhe00amhe_42/page/n53/mode/1up")
    dialog.get_by_text("Удалить связь из древа").click()
    expect(dialog.locator(".empty-panel")).to_be_visible()
    dialog.get_by_label("Закрыть", exact=True).click()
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
    args = parser.parse_args()
    import tempfile
    import threading
    from pathlib import Path

    import uvicorn
    from ancestory.memory import MemoryStore
    from ancestory.web import create_app

    # Start with no model key and an empty disposable memory, even if a real app is running.
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        app = create_app(frontend=Path("web/dist"), memory=MemoryStore(Path(work) / "memory.json"))
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
        server = uvicorn.Server(config)
        sock = config.bind_socket()
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel=args.channel)
        try:
            check(browser.new_page(viewport={"width": 1280, "height": 800}),
                  f"http://127.0.0.1:{sock.getsockname()[1]}/")
        finally:
            server.should_exit = True
            thread.join(5)
        browser.close()
    print("Desktop and mobile scenarios passed.")
